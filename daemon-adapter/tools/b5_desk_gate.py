#!/usr/bin/python3
"""Live Scaler B5 gate: open and stop one QEMU desk under Tools custody, then judge G02.

--check is read-only and sends no Tools request. --run is one gate attempt: it appends the
START line of its desk to LIVE_LINES, runs the check, drives the pinned desk driver's open
and stop, reads the desk back independently of its opener, verifies the Tools-signed debit,
and appends the END line with its exit status. An attempt that still holds a Tools charge
keeps its START line open, without an END, until Tools signs the release.
"""

import argparse
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.append(str(Path(__file__).resolve().parents[1] / "internal" / "headless"))

import b5_desk_driver as driver
import b5_desk_preflight as preflight


UNIT, FRONT, WHAT = "B5-LIVE", "MAIN", "B5-G02"
# LIVE_LINES rule v2: one holder per desk. This gate owns one isolated desk slot.
DESK = "b5-g02"
RESOURCE = f"vm-desk:{DESK}"
HOLD_SECONDS = 2 * 60 * 60
RUN_ID = re.compile(r"[0-9a-f]{32}")
STATE = Path(os.environ.get("B5_GATE_STATE") or Path.home() / ".local/state/viewpoint-main/livedrv-B5")
OWNER = "owner.json"
RETRY_AFTER = 5
# A person must not take part in a run: the gate refuses an attached terminal or display.
CHANNELS = ("stdin_is_a_tty", "operator_display_exported")
PROOFS = ("inventory_independent", "expired_desk_zero_input", "replaced_desk_zero_input",
          "owned_stop", "tools_signed_debit", "zero_operator_touches")
INPUTS = (("owner.json", "the owner configuration that pins the Tools socket, signers and roots"),
          ("profile", "the QEMU desk profile the owner configuration pins"),
          ("adapter", "the QEMU/xpra desk adapter the owner configuration pins"))


class GateRefusal(ValueError):
    def __init__(self, code, reason, recovery, retry_after=None, scope="current_lane"):
        super().__init__(code)
        self.reply = {"code": code, "reason": reason, "retry_after": retry_after,
                      "next_command": {"argv": list(recovery), "scope": scope}}


def entry():
    return os.environ.get("B5_GATE_ENTRY") or str(Path(__file__).resolve())


def command(state, *arguments):
    """This gate's entry with its state directory; the caller adds the mode."""
    return [sys.executable, "-B", entry(), "--state", str(state), *arguments]


def scoped(state, *arguments):
    """The mandated scope around one read-only gate command."""
    return ["systemd-run", "--user", "--scope", "--slice=newton-ia.slice", "-p", "MemoryHigh=6G",
            "-p", "MemoryMax=8G", "env", "-u", "DISPLAY", "-u", "WAYLAND_DISPLAY", "taskset", "-c", "0-15",
            *command(state, *arguments)]


def operator_channel():
    """The channels through which a person could take part in this run."""
    opened = []
    tty = bool(sys.stdin is not None and sys.stdin.isatty())
    if not tty:
        try:
            tty = os.isatty(0)
        except OSError:
            tty = False
    if tty:
        opened.append("stdin_is_a_tty")
    if os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"):
        opened.append("operator_display_exported")
    return opened


def ledger_rows(path):
    """Every readable row of LIVE_LINES; an oversized row fails closed instead of hiding occupancy."""
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, "rb") as source:
        driver.Ledger.checked(os.fstat(source.fileno()))
        yield from preflight.ledger_rows(source, include_tail=True, skip_oversized=False)


def holder(rows, resource, now, window=HOLD_SECONDS, ignore=()):
    """The holder of an open START on resource younger than window, or None."""
    def identity(row):
        return (row.get("front"), row.get("what"),
                row.get("run") or row.get("run_id") or row.get("invocation") or row.get("at"))

    open_rows = {}
    for row in rows:
        if row.get("resource") != resource or row.get("event") not in {"START", "END"}:
            continue
        if row["event"] == "START":
            open_rows[identity(row)] = row
        else:
            open_rows.pop(identity(row), None)
    for key, row in open_rows.items():
        if key in ignore:
            continue
        try:
            at = datetime.fromisoformat(row["at"]) if isinstance(row.get("at"), str) else None
        except ValueError:
            at = None
        # A stamp without a zone cannot be aged out, so its hold counts as young.
        age = None if at is None or at.tzinfo is None else now - at.timestamp()
        if age is None or age < window:
            return {"holder": list(key), "started": row.get("at"), "age_s": age}
    return None


def unsettled(state, skip=None):
    """Gate attempts that have no terminal record, oldest first."""
    root = Path(state) / "gate"
    if not root.is_dir():
        return []
    found = []
    for path in root.iterdir():
        run_id = path.name.removeprefix("desk-")
        if (path.is_dir() and RUN_ID.fullmatch(run_id) and run_id != skip
                and not os.path.lexists(path / "terminal.json")):
            found.append((path.stat().st_mtime_ns, run_id))
    return [run_id for _, run_id in sorted(found)]


def owner_blockers(state, endpoint):
    """MAIN's desk inputs: an owner configuration that pins the adapter and the active socket."""
    state, endpoint = Path(state), Path(endpoint)
    if not os.path.lexists(state / OWNER):
        return [{"code": "DESK_OWNER_UNPROVISIONED", "kind": "evidence", "owner": "MAIN",
                 "reason": "MAIN has not installed under the gate state directory: owner.json (the owner "
                           "configuration that pins the Tools socket, signers and roots).",
                 "required_evidence": "Install the pinned owner configuration with its desk profile and QEMU/xpra adapter."}]
    try:
        config = driver.decode(driver.private_read(state / OWNER))
        if config.get("mode") != driver.TOOLS_SOCKET or Path(config["socket_path"]) != endpoint:
            raise ValueError("owner configuration does not select the Tools next socket")
    except (OSError, ValueError, KeyError, TypeError):
        return [{"code": "DESK_OWNER_UNPROVISIONED", "kind": "evidence", "owner": "MAIN",
                 "reason": "owner.json is unreadable or does not select the active Tools next socket.",
                 "required_evidence": "Install an owner configuration for the active Tools next socket."}]
    missing = []
    for name, what in INPUTS[1:]:
        try:
            present = os.path.lexists(config[name]["path"])
        except (KeyError, TypeError):
            present = False
        if not present:
            missing.append(f"{name} ({what})")
    if not missing:
        return []
    return [{"code": "DESK_OWNER_UNPROVISIONED", "kind": "evidence", "owner": "MAIN",
             "reason": "MAIN has not installed under the gate state directory: " + "; ".join(missing) + ".",
             "required_evidence": "Install the pinned owner configuration with its desk profile and QEMU/xpra adapter."}]


def blockers(live_lines, state, endpoint=None, run_id=None):
    """Read-only: what stops one gate attempt, each with the front that must act."""
    endpoint = preflight.default_socket() if endpoint is None else Path(endpoint)
    found = []
    for code, reason in preflight.blockers(live_lines, endpoint=endpoint):
        owner, evidence = preflight.REQUIRED_EVIDENCE.get(code, ("MAIN", None))
        found.append({"code": code, "reason": reason, "owner": owner, "required_evidence": evidence,
                      "kind": "transient" if code in preflight.TRANSIENT else "evidence"})
    for other in unsettled(state, skip=run_id):
        found.append({"code": "GATE_ATTEMPT_UNSETTLED", "kind": "resume", "owner": None, "run": other,
                      "reason": f"Gate attempt {other} has no terminal record.", "required_evidence": None})
    try:
        ignore = {(FRONT, WHAT, run_id)} if run_id else ()
        held = holder(ledger_rows(live_lines), RESOURCE, time.time(), ignore=ignore)
    except (OSError, ValueError):
        held = None
        if not any(item["code"] == "LIVE_LINES_INVALID" for item in found):
            owner_name, evidence = preflight.REQUIRED_EVIDENCE["LIVE_LINES_INVALID"]
            found.append({"code": "LIVE_LINES_INVALID", "reason": "Cannot verify LIVE_LINES.",
                          "owner": owner_name, "required_evidence": evidence, "kind": "evidence"})
    if held:
        remaining = HOLD_SECONDS if held["age_s"] is None else int(HOLD_SECONDS - held["age_s"]) + 1
        found.append({"code": "DESK_HELD", "kind": "held", "owner": None, "retry_after": max(1, remaining),
                      "reason": f"{held['holder'][0]} holds an open START on {RESOURCE} since {held['started']}.",
                      "required_evidence": None})
    return found + owner_blockers(state, endpoint)


def next_step(state, live_lines, endpoint, found, mode):
    """The r34 next command: resume an open attempt, wait for a holder, the evidence, or a retry."""
    socket_arguments = [] if endpoint is None else ["--socket", str(endpoint)]
    read = scoped(state, "--check", "--live-lines", live_lines, *socket_arguments)
    run = command(state, "--run", "--live-lines", live_lines, *socket_arguments)
    kinds = {item["kind"] for item in found}
    if "resume" in kinds:
        other = next(item["run"] for item in found if item["kind"] == "resume")
        return command(state, "--run", "--run-id", other, "--live-lines", live_lines, *socket_arguments), None
    if "held" in kinds:
        return read, next(item["retry_after"] for item in found if item["kind"] == "held")
    if not found:
        return run, None
    if "evidence" in kinds:
        return read, None
    return (read, RETRY_AFTER) if mode == "--check" else (run, RETRY_AFTER)


def blocked_state(found):
    return sorted([item["code"], item["owner"], item["reason"]] for item in found if item["kind"] == "evidence")


def save(receipts, name, value):
    """Publish one receipt of this attempt under a canonical directory of this user."""
    path = Path(receipts).absolute()
    os.makedirs(path, exist_ok=True)
    if path.resolve() != path or path.stat().st_uid != os.getuid():
        raise PermissionError("receipts need a canonical directory owned by this user")
    return driver.write_record(path / f"{name}.json", value, replace=True)


def check(args, live_lines):
    """The read-only verdict: what blocks the gate and what to run next."""
    endpoint = args.socket
    found = blockers(live_lines, args.state, endpoint=endpoint)
    argv, retry_after = next_step(args.state, live_lines, endpoint, found, "--check")
    kinds = {item["kind"] for item in found}
    leading = {key: found[0][key] for key in ("code", "reason")} if found else {"code": None, "reason": None}
    result = {"unit": UNIT, "gate": WHAT, "desk": RESOURCE, "outcome": "refused" if found else "ready",
              **leading,
              "blockers": found, "retry_after": retry_after,
              "next_command": {"argv": argv, "scope": "after_required_evidence" if "evidence" in kinds
                               else "current_lane"},
              "operator_channels": operator_channel(), "state": str(args.state),
              "tools_revision": preflight.TOOLS_REVISION, "main_revision": preflight.MAIN_REVISION,
              "tools_socket": str(preflight.default_socket() if endpoint is None else endpoint),
              "live_lines": live_lines}
    if args.receipts is not None:
        save(args.receipts, "check", result)
    return result, int(bool(found))


def send(state, run_id, mode, live_lines):
    """Run one desk driver mode inside this scope; return its exit status and JSON reply."""
    argv = ["--inside-owner", "--config", str(Path(state) / OWNER), "--run-id", run_id, mode,
            "--live-lines", live_lines]
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = driver.main(argv)
    try:
        reply = json.loads(out.getvalue()) if out.getvalue().strip() else {}
    except ValueError:
        reply = {}
    if not isinstance(reply, dict):
        reply = {}
    reply.setdefault("code", "DRIVER_FAILED" if status else "DRIVER_SILENT")
    reply.setdefault("reason", err.getvalue().strip()[:500] or "The desk driver did not describe its outcome.")
    return status, reply


def drive(state, run_id, mode, live_lines):
    """An unknown outcome follows the driver's own replay command once before it is reported."""
    status, reply = send(state, run_id, mode, live_lines)
    argv = reply.get("next_command", {}).get("argv", [])
    if status == 4 and reply["code"] == "OUTCOME_UNKNOWN" and "--desk-transaction" in argv:
        replay = ["--inside-owner", "--config", str(Path(state) / OWNER), "--run-id", run_id, "--replay",
                  "--live-lines", str(live_lines),
                  "--desk-transaction", argv[argv.index("--desk-transaction") + 1]]
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            settled = driver.main(replay)
        if settled == 0:
            status, reply = send(state, run_id, mode, live_lines)
    return status, reply


def charged(config, run_id):
    """True once Tools reserved RAM for this run: from then on only a signed release retires it."""
    return config is not None and os.path.lexists(Path(config["journal_root"]) / f"desk-{run_id}" / "grant.json")


def start_ticks(raw):
    """The starttime field of a stat row, after a comm that may hold spaces."""
    return raw[raw.rindex(")") + 2:].split()[19]


def census(scope, proc_root):
    """The desk members as the kernel lists them, independent of the opener's report."""
    found = set()
    for pid in (Path(scope) / "cgroup.procs").read_text(encoding="ascii").split():
        raw = (Path(proc_root) / pid / "stat").read_text(encoding="ascii")
        found.add((int(pid), start_ticks(raw)))
    return found


def member(proc_root, pid, ticks):
    """True while pid is still the registered member: present and started at the same tick."""
    try:
        raw = (Path(proc_root) / str(pid) / "stat").read_text(encoding="ascii")
        return start_ticks(raw) == str(ticks)
    except (OSError, UnicodeError, ValueError, IndexError):
        return False


ENVIRON_LIMIT = 1024 * 1024
RELEASE_LINK_FIELDS = ("release_receipt", "receipt_sha256", "release_basis", "ram_released_bytes")
SHA256_HEX = re.compile(r"[0-9a-f]{64}")


def registered(inventory):
    return {(item["pid"], str(item["start_ticks"])) for item in inventory["members"]}


def _stat_ticks_from_dir(dir_fd):
    stat_fd = os.open("stat", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
    with os.fdopen(stat_fd, "rb", buffering=0) as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise ValueError("member stat entry is not a regular file")
        raw = handle.read(65536).decode("ascii")
    return start_ticks(raw)


def read_member_environ(proc_root, pid, ticks):
    """Read /proc/<pid>/environ bound to (pid, start_ticks) before and after reading."""
    expected = str(ticks)
    proc_dir = Path(proc_root) / str(pid)
    dir_fd = os.open(proc_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        dir_stat = os.fstat(dir_fd)
        if _stat_ticks_from_dir(dir_fd) != expected:
            raise ValueError("registered start_ticks mismatch before environ read")
        env_fd = os.open("environ", os.O_RDONLY | os.O_NOFOLLOW, dir_fd=dir_fd)
        chunks = bytearray()
        with os.fdopen(env_fd, "rb", buffering=0) as handle:
            if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
                raise ValueError("member environ entry is not a regular file")
            while True:
                chunk = handle.read(65536)
                if not chunk:
                    break
                chunks.extend(chunk)
                if len(chunks) > ENVIRON_LIMIT:
                    raise ValueError("member environ exceeds read bound")
        after_info = proc_dir.lstat()
        if (not stat.S_ISDIR(after_info.st_mode)
                or (after_info.st_dev, after_info.st_ino) != (dir_stat.st_dev, dir_stat.st_ino)
                or _stat_ticks_from_dir(dir_fd) != expected
                or not member(proc_root, pid, expected)):
            raise ValueError("member identity changed or vanished during environ read")
        return bytes(chunks)
    finally:
        os.close(dir_fd)


def inspect_member_channels(inventory, proc_root):
    """Verify every registered (pid, start_ticks) member's environment and check display channels."""
    members = sorted(registered(inventory))
    if not members:
        return [], "No registered desk members to verify."
    channels = []
    problems = []
    for pid, ticks in members:
        try:
            raw = read_member_environ(proc_root, pid, ticks)
        except (OSError, UnicodeError, ValueError, IndexError) as error:
            problems.append(f"pid={pid} start_ticks={ticks}: {error}")
            continue
        for item in raw.split(b"\x00"):
            if item.startswith((b"DISPLAY=", b"WAYLAND_DISPLAY=")) and item.split(b"=", 1)[1]:
                if "member_operator_display_exported" not in channels:
                    channels.append("member_operator_display_exported")
    return channels, ("; ".join(problems) if problems else None)


def member_operator_channels(inventory, proc_root):
    """Check whether any registered desk member exports an operator display channel."""
    channels, problem = inspect_member_channels(inventory, proc_root)
    if problem is not None:
        raise ValueError(f"Member environment verification failed: {problem}")
    return channels


def _nonneg_ns(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None


def sample_touch_observer(adapter_mod, inventory, journal, stage):
    """Read a fresh touch-observer report for the requested stage and incarnation."""
    if stage not in {"live", "retired"}:
        return None, f"Unsupported touch observer stage: {stage}."
    observe_touches = getattr(adapter_mod, "observe_touches", None)
    if observe_touches is None:
        return None, "The pinned desk adapter exposes no observe_touches(); operator touch evidence is missing."
    try:
        report = observe_touches(inventory, journal, stage)
    except (driver.DriverRefusal, driver.DeskRefusal, OSError, ValueError, KeyError, TypeError) as error:
        return None, f"{type(error).__name__}: {error}"
    gate_now_ns = time.monotonic_ns()
    sampled_ns = _nonneg_ns(report.get("sampled_mono_ns")) if isinstance(report, dict) else None
    if (not isinstance(report, dict)
            or not isinstance(report.get("observer"), str) or not report["observer"]
            or report.get("incarnation") != inventory["incarnation"]
            or report.get("stage") != stage
            or type(report.get("operator_touches")) is not int or report["operator_touches"] < 0
            or type(report.get("sample_seq")) is not int or report["sample_seq"] < 1
            or sampled_ns is None
            or type(report.get("sampled_through_retirement")) is not bool):
        return None, f"Invalid {stage} touch observer report."
    if stage == "live":
        if report["sampled_through_retirement"] is not False:
            return None, "Live touch observer report falsely claims retirement sampling."
        if sampled_ns > gate_now_ns:
            return None, "Live touch observer report sample time exceeds the gate monotonic clock."
    else:
        if report["sampled_through_retirement"] is not True:
            return None, "Retired touch observer report did not sample through retirement."
        try:
            closure = driver.read_record(Path(journal) / "closure.json")
            closure_ns = _nonneg_ns(closure.get("observed_mono_ns"))
        except (OSError, ValueError, TypeError, AttributeError):
            closure = None
            closure_ns = None
        if (not isinstance(closure, dict)
                or not isinstance(closure.get("closure"), dict)
                or closure["closure"].get("incarnation") != inventory["incarnation"]
                or closure_ns is None or sampled_ns < closure_ns):
            return None, "Retired touch observer report does not postdate verified desk closure."
        if sampled_ns > gate_now_ns:
            return None, "Retired touch observer report sample time exceeds the gate monotonic clock."
    return {
        "observer": report["observer"],
        "incarnation": report["incarnation"],
        "stage": stage,
        "operator_touches": report["operator_touches"],
        "sample_seq": report["sample_seq"],
        "sampled_mono_ns": str(sampled_ns),
        "sampled_through_retirement": report["sampled_through_retirement"],
    }, None


def valid_release_link(link, *, basis=None):
    return (isinstance(link, dict)
            and set(link) == set(RELEASE_LINK_FIELDS)
            and isinstance(link["release_receipt"], str) and bool(link["release_receipt"])
            and isinstance(link["receipt_sha256"], str) and bool(SHA256_HEX.fullmatch(link["receipt_sha256"]))
            and isinstance(link["release_basis"], str) and bool(link["release_basis"])
            and (basis is None or link["release_basis"] == basis)
            and type(link["ram_released_bytes"]) is int and link["ram_released_bytes"] > 0)


def verified_release_link(config, run_id, stopped):
    """Return ledger/terminal linkage fields only after verifying Tools' release signature."""
    if not isinstance(stopped, dict) or not isinstance(stopped.get("release_receipt"), str):
        return None
    try:
        journal = Path(config["journal_root"]) / f"desk-{run_id}"
        contract = driver.DeskContract(config["contract_root"])
        grant = contract.validate("admission_grant", driver.read_record(journal / "grant.json"))
        receipt = driver.read_record(journal / "release.json")
        tools_key, main_key, _ = driver.load_signers(config)
        driver.verify_signature(grant, *tools_key)
        if grant["admission_request_id"] != driver.transactions(run_id)["grant"]:
            return None
        basis = receipt.get("release_basis")
        if basis == "unclaimed_withdrawn":
            contract.validate("desk_release_receipt", receipt)
            driver.verify_signature(receipt, *tools_key)
        elif basis == "unclaimed_fenced":
            contract.validate("release_receipt", receipt)
            driver.verify_signature(receipt, *tools_key)
        elif basis in {"reaped", "never_started"}:
            witness = contract.validate("reap_witness", driver.read_record(journal / "witness.json"))
            driver.verify_signature(witness, *main_key)
            driver.verify_release(contract, receipt, grant, witness, tools_key)
        else:
            return None
        if (driver.selected(receipt, driver.WITNESS_BINDING) != driver.selected(grant, driver.WITNESS_BINDING)
                or receipt.get("disposition") != "released"
                or receipt.get("prior_admission_receipt_ref") != grant["receipt_ref"]
                or receipt.get("ram_released_bytes") != grant["ram_reservation_bytes"]):
            return None
        digest_hex = driver.digest(receipt)
        link = {
            "release_receipt": receipt["receipt_id"],
            "receipt_sha256": digest_hex,
            "release_basis": receipt["release_basis"],
            "ram_released_bytes": receipt["ram_released_bytes"],
        }
        if (not valid_release_link(link)
                or link["release_receipt"] != stopped.get("release_receipt")
                or link["receipt_sha256"] != stopped.get("receipt_sha256")
                or link["release_basis"] != stopped.get("release_basis")
                or link["ram_released_bytes"] != stopped.get("ram_released_bytes")):
            return None
        return link
    except (OSError, ValueError, KeyError, TypeError, driver.ValidationError,
            driver.InvalidSignature, driver.RuntimeFailure):
        return None


def live_proofs(config, run_id, opened, now):
    """Read the opened desk back without trusting its opener, then test its input gate."""
    journal = Path(config["journal_root"]) / f"desk-{run_id}"
    result, problem = dict.fromkeys(PROOFS[:3], False), None
    try:
        inventory = driver.read_record(journal / "launch.json")["inventory"]
        names = registered(inventory)
        payload = driver.read_evidence(Path(config["evidence_root"]) / f"{opened['launch']['id']}.json")
        proc_root = config.get("proc_root", "/proc")
        observed = census(inventory["scope"]["path"], proc_root)
        result["inventory_independent"] = (names == observed and bool(names)
                                           and driver.hash_bytes(payload) == opened["launch"]["sha256"]
                                           and driver.decode(payload) == inventory)
        result["observed_members"] = sorted(names)
        adapter_mod = driver.load_desk_adapter(config["adapter"])
        member_channels, member_problem = inspect_member_channels(inventory, proc_root)
        result["live_operator_channels"] = operator_channel() + member_channels
        result["member_channels_verified"] = member_problem is None
        result["member_channels_problem"] = member_problem
        touch_live, touch_problem = sample_touch_observer(adapter_mod, inventory, journal, "live")
        result["touch_observer_live"] = touch_live
        result["touch_observer_problem"] = touch_problem
        dispatch = getattr(adapter_mod, "dispatch", None)
        if dispatch is None:
            return result, "The pinned desk adapter exposes no dispatch(); its input gate cannot be tested."
        expiry = opened["expires_mono_ns"]
        # One no-op input per case: the adapter's gate takes each pair as the desk's whole authorization.
        sent = {"live": dispatch(inventory, journal, inventory["incarnation"], expiry),
                "expired": dispatch(inventory, journal, inventory["incarnation"], str(int(now) - 1)),
                "replaced": dispatch(inventory, journal, inventory["incarnation"] + "-replaced", expiry)}
        counts = {name: value.get("dispatches") if isinstance(value, dict) else None for name, value in sent.items()}
        result["input_dispatches"] = counts
        # The live desk must take exactly one: a probe that never sees input would pass vacuously.
        result["expired_desk_zero_input"] = counts["live"] == 1 and counts["expired"] == 0
        result["replaced_desk_zero_input"] = counts["live"] == 1 and counts["replaced"] == 0
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        problem = f"{type(error).__name__}: {error}"
    return result, problem


def evaluate_touch_proofs(config, run_id, live, startup_touches):
    """Require verified member environments, closed operator channels, and fresh live/retired snapshots."""
    post_touches = operator_channel()
    if live is None:
        return False, None, {"live": None, "retired": None, "member_channels_verified": False,
                             "problem": "Desk never produced live touch evidence."}
    live_channels = list(live.get("live_operator_channels") or ())
    all_channels = [*startup_touches, *live_channels, *post_touches]
    member_verified = live.get("member_channels_verified") is True
    touch_live = live.get("touch_observer_live")
    touch_problem = live.get("member_channels_problem") or live.get("touch_observer_problem")
    touch_retired = None
    try:
        journal = Path(config["journal_root"]) / f"desk-{run_id}"
        inventory = driver.read_record(journal / "launch.json")["inventory"]
        if inventory is not None:
            adapter_mod = driver.load_desk_adapter(config["adapter"])
            touch_retired, retired_problem = sample_touch_observer(adapter_mod, inventory, journal, "retired")
            if touch_problem is None:
                touch_problem = retired_problem
    except (OSError, ValueError, KeyError, TypeError) as error:
        if touch_problem is None:
            touch_problem = f"{type(error).__name__}: {error}"
    fresh_pair = (
        touch_live is not None and touch_retired is not None
        and touch_live.get("stage") == "live" and touch_retired.get("stage") == "retired"
        and touch_live.get("sampled_through_retirement") is False
        and touch_retired.get("sampled_through_retirement") is True
        and touch_live["observer"] == touch_retired["observer"]
        and touch_live["incarnation"] == touch_retired["incarnation"]
        and touch_retired["sample_seq"] > touch_live["sample_seq"]
        and int(touch_retired["sampled_mono_ns"]) >= int(touch_live["sampled_mono_ns"])
        and touch_retired["operator_touches"] >= touch_live["operator_touches"]
    )
    if not fresh_pair and touch_problem is None:
        touch_problem = "Touch observer reports do not form a fresh live-to-retired sequence."
    if not member_verified and touch_problem is None:
        touch_problem = "Registered member environments were not verified."
    summary = {"live": touch_live, "retired": touch_retired,
               "member_channels_verified": member_verified, "problem": touch_problem}
    if not member_verified or not fresh_pair:
        observed_bad = max(
            len(all_channels),
            touch_live["operator_touches"] if isinstance(touch_live, dict) else 0,
            touch_retired["operator_touches"] if isinstance(touch_retired, dict) else 0,
        )
        return False, (observed_bad if observed_bad > 0 else None), summary
    count = max(touch_live["operator_touches"], touch_retired["operator_touches"], len(all_channels))
    return count == 0 and not all_channels, count, summary


def verified_reaped_journal_link(config, run_id):
    """Independently verify grant.json, witness.json, and release.json for a reaped pass."""
    if not isinstance(config, dict):
        return None
    journal = Path(config["journal_root"]) / f"desk-{run_id}"
    contract = driver.DeskContract(config["contract_root"])
    grant, receipt, witness = (driver.read_record(journal / name) for name in
                               ("grant.json", "release.json", "witness.json"))
    contract.validate("admission_grant", grant)
    contract.validate("reap_witness", witness)
    tools_key, main_key, _ = driver.load_signers(config)
    driver.verify_signature(grant, *tools_key)
    driver.verify_signature(witness, *main_key)
    driver.verify_release(contract, receipt, grant, witness, tools_key)
    candidate_link = {
        "release_receipt": receipt["receipt_id"],
        "receipt_sha256": driver.digest(receipt),
        "release_basis": receipt["release_basis"],
        "ram_released_bytes": receipt["ram_released_bytes"],
    }
    if (not valid_release_link(candidate_link, basis="reaped")
            or grant["admission_request_id"] != driver.transactions(run_id)["grant"]
            or candidate_link["ram_released_bytes"] != grant["ram_reservation_bytes"]
            or receipt["proof_ref"] != {"id": witness["witness_id"], "sha256": driver.digest(witness)}):
        return None
    return candidate_link


def locked_attempt_rows(ledger):
    """Read this gate attempt's scheduling rows while holding the exclusive ledger lock."""
    with ledger.reader() as source:
        fd = source.fileno()
        driver.fcntl.flock(fd, driver.fcntl.LOCK_EX)
        ledger.checked_identity(fd)
        return [row for row in ledger.rows(source) if ledger.row_owner(row) == ledger.owner]


def ensure_gate_start(ledger, **fields):
    """Append or confirm a single START row for this gate run without duplicating after END."""
    rows = locked_attempt_rows(ledger)
    if not rows:
        ledger.emit("START", **fields)
        rows = locked_attempt_rows(ledger)
        if len(rows) != 1 or rows[0].get("event") != "START" or rows[0].get("resource") != fields.get("resource"):
            raise driver.LedgerConflict("durable gate START record was not confirmed")
        return
    first = rows[0]
    if (first.get("event") != "START" or first.get("resource") != fields.get("resource")
            or len(rows) > 2 or (len(rows) == 2 and rows[1].get("event") != "END")):
        raise driver.LedgerConflict("existing gate scheduling bracket is invalid")
    if len(rows) == 1:
        ledger.emit("START", **fields)
    else:
        ledger.verify_identity()


def ensure_gate_end(ledger, **fields):
    """Append or confirm a single durable fsynced END row under the ledger lock before terminal return."""
    rows = locked_attempt_rows(ledger)
    if (not rows or len(rows) > 2 or rows[0].get("event") != "START"
            or rows[0].get("resource") != fields.get("resource")
            or (len(rows) == 2 and (
                rows[1].get("event") != "END"
                or any(rows[1].get(key) != value for key, value in fields.items())
            ))):
        raise driver.LedgerConflict("durable gate END record does not match terminal transition")
    ledger.emit("END", **fields)
    rows = locked_attempt_rows(ledger)
    if (len(rows) != 2 or rows[0].get("event") != "START" or rows[1].get("event") != "END"
            or rows[0].get("resource") != fields.get("resource")
            or any(rows[1].get(key) != value for key, value in fields.items())):
        raise driver.LedgerConflict("durable gate END record does not match terminal transition")


def verified_reaped_link_or_none(config, run_id):
    try:
        return verified_reaped_journal_link(config, run_id)
    except (OSError, ValueError, KeyError, TypeError, IndexError,
            driver.ValidationError, driver.InvalidSignature, driver.RuntimeFailure):
        return None


def retired_proofs_with_link(config, run_id, opened, stopped, siblings):
    """After stop: verify owned absence and derive debit proof + END link from one verified release.json."""
    journal = Path(config["journal_root"]) / f"desk-{run_id}"
    result = {"owned_stop": False, "tools_signed_debit": False}
    release_link = None
    problem = None
    try:
        inventory = driver.read_record(journal / "launch.json")["inventory"]
        if inventory is not None:
            scope = Path(inventory["scope"]["path"])
            lingering = sorted(item for item in registered(inventory)
                               if member(config.get("proc_root", "/proc"), *item))
            siblings_after = set(os.listdir(config["cgroup_root"])) - {scope.name}
            result["owned_stop"] = (not lingering and not os.path.lexists(scope)
                                    and siblings - {scope.name} == siblings_after)
            result["lingering_members"] = [list(item) for item in lingering]
        candidate_link = verified_reaped_journal_link(config, run_id)
        debit_ok = (
            candidate_link is not None
            and candidate_link["release_receipt"] == stopped.get("release_receipt")
            and candidate_link["receipt_sha256"] == stopped.get("receipt_sha256")
            and candidate_link["release_basis"] == stopped.get("release_basis")
            and candidate_link["ram_released_bytes"] == opened.get("ram_reservation_bytes")
            and candidate_link["ram_released_bytes"] == stopped.get("ram_released_bytes")
        )
        result["tools_signed_debit"] = debit_ok
        if debit_ok:
            release_link = candidate_link
    # A proof that cannot be read fails; it never leaves a retired desk without a terminal.
    except (OSError, ValueError, KeyError, TypeError, IndexError,
            driver.ValidationError, driver.InvalidSignature, driver.RuntimeFailure) as error:
        problem = f"{type(error).__name__}: {error}"
    result["release_receipt"] = release_link["release_receipt"] if release_link else stopped.get("release_receipt")
    return result, release_link, problem


def retired_proofs(config, run_id, opened, stopped, siblings):
    """After the stop: only this desk's registered members left, and Tools signed the debit."""
    result, _, problem = retired_proofs_with_link(config, run_id, opened, stopped, siblings)
    return result, problem


def judge(proofs):
    """G02: add/stop returns an independent inventory and a signed debit; a replaced or expired
    desk gives zero input. A proof that was not reached fails the gate."""
    failed = [name for name in PROOFS if proofs.get(name) is not True]
    return {"g02": "fail" if failed else "pass", "failed_proofs": failed}


def finish(attempt, ledger, proofs, stage, reply, args, run_id, touches, block, *,
           touch_count=False, release_link=None):
    """Write the one terminal of this attempt and close its bracket in LIVE_LINES."""
    proofs = dict(proofs)
    has_reaped_link = valid_release_link(release_link, basis="reaped")
    if proofs.get("tools_signed_debit") is True and not has_reaped_link:
        proofs["tools_signed_debit"] = False
    verdict = judge(proofs)
    if verdict["g02"] == "pass" and not has_reaped_link:
        verdict = {"g02": "fail", "failed_proofs": ["tools_signed_debit"]}
    if verdict["g02"] == "fail" and stage == "done" and not reply.get("code"):
        reply = {"code": "PROOF_FAILED", "reason": "Failed proofs: " + ", ".join(verdict["failed_proofs"])}
    status = int(verdict["g02"] == "fail")
    if not status and not valid_release_link(release_link, basis="reaped"):
        raise driver.LedgerConflict("passing gate terminal lacks verified release.json linkage")
    link = dict(release_link) if valid_release_link(release_link) else {}
    reported_touches = len(touches) if touch_count is False else touch_count
    basis = [f"no {name}" for name in CHANNELS]
    observer = proofs.get("touch_observer") if isinstance(proofs, dict) else None
    if isinstance(observer, dict):
        if observer.get("member_channels_verified") is True:
            basis.append("no member_operator_display_exported")
        retired_obs = observer.get("retired")
        if isinstance(retired_obs, dict) and retired_obs.get("sampled_through_retirement") is True:
            basis.append(f"touch_observer:{retired_obs['observer']}:seq={retired_obs['sample_seq']}")
    result = {"unit": UNIT, "gate": WHAT, "run": run_id, "desk": RESOURCE, **verdict,
              "outcome": "passed" if not status else "failed", "stage": stage,
              "code": reply.get("code"), "reason": reply.get("reason"), "rc": status, "proofs": proofs,
              "operator_touches": reported_touches, "operator_touch_basis": basis,
              **link,
              "receipts": None if args.receipts is None else str(args.receipts),
              "retry_after": None, "next_command": {"argv": scoped(args.state, "--check", "--live-lines",
                                                                   str(ledger.path)),
                                                    # Evidence another front owns gates the next read too.
                                                    "scope": "after_required_evidence" if block else "current_lane"}}
    ensure_gate_end(ledger, resource=RESOURCE, rc=status, g02=verdict["g02"], stage=stage,
                    code=reply.get("code"), **link)
    driver.write_record(attempt / "terminal.json", result)
    if block:
        driver.write_record(Path(args.state) / "gate" / "blocked-state.json",
                            {"run": run_id, "blockers": block, "at": time.time()}, replace=True)
    if args.receipts is not None:
        save(args.receipts, "proofs", {"proofs": proofs, "stage": stage})
        save(args.receipts, "terminal", result)
    return result, status


def run(args):
    """One gate attempt, driven to its terminal or left open with its charge."""
    state, live_lines = args.state, str(Path(args.live_lines).resolve())
    resume = args.run_id is not None
    run_id = args.run_id or uuid.uuid4().hex
    socket_arguments = [] if args.socket is None else ["--socket", str(args.socket)]
    found = blockers(live_lines, state, endpoint=args.socket, run_id=run_id if resume else None)
    receipt_arguments = [] if args.receipts is None else ["--receipts", str(args.receipts)]
    again = command(state, "--run", "--run-id", run_id, "--live-lines", live_lines,
                    *socket_arguments, *receipt_arguments)
    touches = operator_channel()
    if touches:
        raise GateRefusal("OPERATOR_CHANNEL_OPEN", "The gate runs unattended; detach the terminal or the "
                          f"operator display: {', '.join(touches)}.", again)
    block = blocked_state(found)
    if not resume:
        for item in found:
            # Another holder or an open attempt is answered before this run touches the ledger.
            if item["kind"] in {"resume", "held"}:
                raise GateRefusal(item["code"], item["reason"],
                                  *next_step(state, live_lines, args.socket, found, "--run"))
        transient = next((item for item in found if item["kind"] == "transient"), None)
        if transient:
            raise GateRefusal(transient["code"], transient["reason"], again, RETRY_AFTER)
        settled_path = Path(state) / "gate" / "blocked-state.json"
        if block and os.path.lexists(settled_path) and driver.read_record(settled_path)["blockers"] == block:
            settled = driver.read_record(settled_path)
            raise GateRefusal("G02_BLOCKED_UNCHANGED",
                              f"Run {settled['run']} already attempted this blocked state; no desk was opened again.",
                              scoped(state, "--check", "--live-lines", live_lines), None, "after_required_evidence")
    os.makedirs(Path(state) / "gate", mode=0o700, exist_ok=True)
    attempt = driver.prepare_attempt(Path(state) / "gate", run_id)
    with driver.owned(attempt):
        check_cmd = scoped(state, "--check", "--live-lines", live_lines, *socket_arguments)
        terminal = attempt / "terminal.json"
        if os.path.lexists(terminal):
            result = driver.read_record(terminal)
            if result.get("g02") == "pass":
                verified_link = verified_reaped_link_or_none(owner(state), run_id)
                if (not valid_release_link(verified_link, basis="reaped")
                        or any(result.get(k) != v for k, v in verified_link.items())):
                    raise GateRefusal("LIVE_LINES_INVALID",
                                      "Passing gate terminal lacks verified release.json linkage.",
                                      check_cmd, None, "after_required_evidence")
                try:
                    ledger = driver.Ledger(live_lines, run_id, what=WHAT)
                    ensure_gate_end(ledger, resource=RESOURCE, rc=0, g02="pass",
                                    stage=result.get("stage", "done"), code=result.get("code"),
                                    **verified_link)
                except driver.LedgerFull as error:
                    invalid = any(item["code"] == "LIVE_LINES_INVALID" for item in found)
                    raise GateRefusal("LIVE_LINES_INVALID" if invalid else "LIVE_LINES_FULL",
                                      "Cannot verify LIVE_LINES." if invalid else str(error),
                                      check_cmd, None, "after_required_evidence") from error
                except (driver.LedgerConflict, ValueError) as error:
                    raise GateRefusal("LIVE_LINES_INVALID", "Cannot verify LIVE_LINES.",
                                      check_cmd, None, "after_required_evidence") from error
            return result, 0 if result["g02"] == "pass" else 1
        try:
            ledger = driver.Ledger(live_lines, run_id, what=WHAT)
            ensure_gate_start(ledger, resource=RESOURCE, gate=WHAT, tools_revision=preflight.TOOLS_REVISION,
                              main_revision=preflight.MAIN_REVISION)
        except driver.LedgerConflict as error:
            raise GateRefusal("LIVE_LINES_CONFLICT", str(error), check_cmd, RETRY_AFTER) from error
        except driver.LedgerFull as error:
            invalid = any(item["code"] == "LIVE_LINES_INVALID" for item in found)
            raise GateRefusal("LIVE_LINES_INVALID" if invalid else "LIVE_LINES_FULL",
                              "Cannot verify LIVE_LINES." if invalid else str(error),
                              check_cmd, None, "after_required_evidence") from error
        except (OSError, ValueError) as error:
            raise GateRefusal("LIVE_LINES_INVALID", "Cannot verify LIVE_LINES.", check_cmd,
                              None, "after_required_evidence") from error
        config = owner(state)
        evidence = [item for item in found if item["kind"] == "evidence"]
        if not charged(config, run_id) and evidence:
            reply = {**evidence[0], "reason": "; ".join(f"{item['code']}: {item['reason']}" for item in evidence)}
            return finish(attempt, ledger, dict.fromkeys(PROOFS), "check", reply, args, run_id, touches, block)
        desk_attempt = Path(config["journal_root"]) / f"desk-{run_id}"
        if (os.path.lexists(desk_attempt / "terminal-open.json")
                and (os.path.lexists(desk_attempt / "stop-request.json")
                     or os.path.lexists(desk_attempt / "terminal-stop.json"))
                and (os.path.lexists(attempt / "proofs-live.json")
                     or driver.read_record(desk_attempt / "terminal-open.json").get("launch") is None)):
            status, opened = 0, driver.read_record(desk_attempt / "terminal-open.json")
        else:
            status, opened = drive(state, run_id, "--open", live_lines)
        if status != 0:
            open_release = None
            if charged(config, run_id):
                desk_attempt = Path(config["journal_root"]) / f"desk-{run_id}"
                if driver.readiness_refusal(desk_attempt) is None:
                    raise GateRefusal("DESK_CHARGE_HELD", "The desk open was refused after Tools reserved its RAM; "
                                      "the attempt stays open until its stop retires it.", again,
                                      opened.get("retry_after"))
                status, stopped = drive(state, run_id, "--stop", live_lines)
                if status != 0:
                    raise GateRefusal(stopped["code"], stopped["reason"], again, stopped.get("retry_after"))
                if args.receipts is not None:
                    save(args.receipts, "stop", stopped)
                open_release = verified_release_link(config, run_id, stopped)
            if opened["code"] == "OUTCOME_UNKNOWN":
                raise GateRefusal("OUTCOME_UNKNOWN", opened["reason"], again, None)
            return finish(attempt, ledger, dict.fromkeys(PROOFS), "open", opened, args, run_id, touches, None,
                          release_link=open_release)
        if args.receipts is not None:
            save(args.receipts, "open", opened)
        proofs = dict.fromkeys(PROOFS[:3], False)
        siblings = set()
        live = None
        if opened.get("launch") is not None:
            record, names = attempt / "proofs-live.json", attempt / "siblings.json"
            if not os.path.lexists(record):
                live_data, problem = live_proofs(config, run_id, opened, time.monotonic_ns())
                # The readback is taken once: repeating it would input the desk a second time.
                driver.write_record(record, {**live_data, "problem": problem})
                driver.write_record(names, sorted(set(os.listdir(config["cgroup_root"]))))
            live = driver.read_record(record)
            proofs.update({name: live[name] for name in PROOFS[:3]})
            proofs["input_dispatches"] = live.get("input_dispatches")
            proofs["readback_problem"] = live.get("problem")
            siblings = set(driver.read_record(names))
        status, stopped = drive(state, run_id, "--stop", live_lines)
        if status != 0:
            if stopped["code"] == "DESK_NOT_OPEN":
                return finish(attempt, ledger, proofs, "stop", stopped, args, run_id, touches, None)
            # The charge stays and so does the START line, until a resume retires it.
            raise GateRefusal(stopped["code"], stopped["reason"], again, stopped.get("retry_after"))
        if args.receipts is not None:
            save(args.receipts, "stop", stopped)
        retired, release_link, problem = retired_proofs_with_link(config, run_id, opened, stopped, siblings)
        proofs.update(retired)
        proofs["retirement_problem"] = problem
        zero_touches, touch_count, touch_observer = evaluate_touch_proofs(config, run_id, live, touches)
        proofs["zero_operator_touches"] = zero_touches
        proofs["touch_observer"] = touch_observer
        verdict = judge(proofs)
        reply = ({"code": None, "reason": None} if not verdict["failed_proofs"] else
                 {"code": "PROOF_FAILED", "reason": "Failed proofs: " + ", ".join(verdict["failed_proofs"])})
        return finish(attempt, ledger, proofs, "done", reply, args, run_id, touches, None,
                      touch_count=touch_count, release_link=release_link)


def owner(state):
    """The installed owner configuration, or None while MAIN has not published it."""
    try:
        return driver.decode(driver.private_read(Path(state) / OWNER))
    except (OSError, ValueError, TypeError):
        return None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=STATE, help="Gate state directory next to the preflight")
    parser.add_argument("--live-lines", required=True, type=Path)
    parser.add_argument("--socket", type=Path, help="Tools next socket; default: this user's runtime directory")
    parser.add_argument("--receipts", type=Path, help="Directory that receives this command's receipts")
    parser.add_argument("--run-id", help="Resume this gate attempt; a new attempt gets a fresh id")
    parser.add_argument("--inside-scope", action="store_true", help=argparse.SUPPRESS)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="Report what blocks the gate; sends no Tools request")
    mode.add_argument("--run", action="store_true", help="Run the gate once: open, read back, stop, retire")
    args = parser.parse_args(argv)
    if args.run_id is not None and not RUN_ID.fullmatch(args.run_id):
        parser.error("--run-id must be 32 lowercase hex digits")
    if args.check and (args.run_id is not None or args.inside_scope):
        parser.error("--check takes neither --run-id nor --inside-scope")
    args.state = args.state.absolute()
    args.socket = None if args.socket is None else args.socket.absolute()
    args.receipts = None if args.receipts is None else args.receipts.absolute()
    live_lines = str(Path(args.live_lines).resolve())
    socket_arguments = [] if args.socket is None else ["--socket", str(args.socket)]
    try:
        if driver.MISSING_RUNTIME is not None:
            # canonical() belongs to the missing runtime; this reply is flat JSON.
            reply = {"unit": UNIT, "gate": WHAT, "outcome": "refused", "code": "GATE_RUNTIME_UNAVAILABLE",
                     "reason": f"This interpreter cannot load {driver.MISSING_RUNTIME}; the gate did not run.",
                     "retry_after": None, "next_command": {
                         "argv": (scoped if args.check else command)(args.state, "--check" if args.check else "--run",
                                                                     "--live-lines", live_lines, *socket_arguments),
                         "scope": "after_required_evidence"}}
            sys.stdout.buffer.write(json.dumps(reply, sort_keys=True, separators=(",", ":"),
                                               ensure_ascii=False).encode() + b"\n")
            return 3
        if args.check:
            result, status = check(args, live_lines)
            print(driver.canonical(result).decode())
            return status
        if not args.inside_scope:
            # The scope runs the gate itself: without the mark it would launch a scope of its own.
            chosen = ["--run", "--inside-scope", "--live-lines", live_lines, *socket_arguments]
            chosen += ["--run-id", args.run_id] * (args.run_id is not None)
            chosen += ["--receipts", str(args.receipts)] * (args.receipts is not None)
            return driver.launch_owner(command(args.state, *chosen))
        result, status = run(args)
        print(driver.canonical(result).decode())
        return status
    except GateRefusal as error:
        print(driver.canonical({"unit": UNIT, "gate": WHAT, "outcome": "refused", "desk": RESOURCE,
                                **error.reply}).decode())
        return 4 if error.reply["code"] == "OUTCOME_UNKNOWN" else 1
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
