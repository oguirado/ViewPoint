"""Request balanced ABBA Firecracker attempts with common host and workload pins."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryFile
import time
from uuid import uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from jsonschema.exceptions import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "internal/headless"))
from fc_boot import Contract, canonical, decode, digest, selected, verify_signature, write_record
from fc_boot_medicion import (PENDING_REASONS, Attempt, all_ok, boot_id, finalize_missing, lock,
                              materialize, read, retry_fields, tools_identity, write_plan)
from fc_boot_owner import private_read

DISPATCH_TIMEOUT = 180
DESCRIBE_TIMEOUT = 30
LIVE_ROW_LIMIT = 1 << 16


def recover_command(directory):
    return shlex.join([sys.executable, "-B", str(Path(__file__).resolve()),
                       "--recover", "--output", str(directory)])


def refusal(fields):
    print(canonical({"status": "MEDICION_REFUSED", **fields}).decode(), file=sys.stderr)


def plan(identities, n, run_id):
    if n <= 0 or identities["A"]["build"] == identities["B"]["build"]:
        raise ValueError("Require a positive count and distinct build identities")
    if any(identities["A"][field] != identities["B"][field] for field in ("boot_id", "pins")):
        raise ValueError("Paired runners must share a boot and workload pins")
    order = ("ABBA" * ((n + 1) // 2))[:2 * n]
    return [{"join_id": f"{run_id}-{index}", "identity": identities[arm],
             "fields": {"run_id": run_id, "arm": arm, "ordinal": index}}
            for index, arm in enumerate(order, start=1)]


def wait_runner(command, timeout, *, stdout=None, offline=False):
    # The owner may outlive the coordinator to complete custody. Never hand it
    # the caller's capture pipes. Publish completed output from regular files.
    with TemporaryFile() as output, TemporaryFile() as errors:
        with_stdout = output if stdout is None else stdout
        child = subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL,
                                 stdout=with_stdout, stderr=errors)
        try:
            status = child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            if offline:
                # Only the direct, isolated describe child is eligible.
                pid = child.pid
                if type(pid) is int and pid > 1 and pid not in {os.getpid(), os.getpgrp()}:
                    try:
                        with os.fdopen(os.pidfd_open(pid), "rb") as handle:
                            if os.getpgid(pid) == pid:
                                signal.pidfd_send_signal(handle.fileno(), signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                child.wait(timeout=1)
            raise
        for source, target in ((output, sys.stdout), (errors, sys.stderr)):
            source.seek(0)
            with open(source.fileno(), encoding="utf-8", errors="replace", closefd=False) as text:
                shutil.copyfileobj(text, target)
            target.flush()
        return status


def describe(runner):
    command = [runner, "--describe"]
    with TemporaryFile(mode="w+t") as output:
        status = wait_runner(command, DESCRIBE_TIMEOUT, stdout=output, offline=True)
        if status:
            raise subprocess.CalledProcessError(status, command)
        output.seek(0)
        line, = (line for line in output if line.startswith("MEDICION_BUILD "))
    return json.loads(line.removeprefix("MEDICION_BUILD "))


def run(directory, runners, n, *, identities=None):
    if identities is None:
        identities = {arm: describe(runner) for arm, runner in runners.items()}
    run_id = "medicion-" + uuid4().hex
    entries = plan(identities, n, run_id)
    recovery = recover_command(directory)
    for entry in entries:
        runner = str(runners[entry["fields"]["arm"]])
        entry["fields"]["recovery"] = {"check": shlex.join([runner, "--check"]),
                                       "replay": shlex.join([runner, "--run-id", entry["join_id"], "--replay-pending"]),
                                       "recover": recovery}
    failed = False
    block = None
    active = None
    custody = {field: set() for field in ("authority_attempt_id", "vm_incarnation", "release_receipt_id")}
    with write_plan(directory, entries) as records:
        try:
            for name, record in records.items():
                if block is not None:
                    finalize_missing(record.directory, "held", block["reason"], retry=block)
                    continue
                if boot_id() != record.assigned["boot_id"]:
                    block = retry_fields("HOST_BOOT_CHANGED", record.assigned["recovery"]["check"])
                    finalize_missing(record.directory, "held", block["reason"], retry=block)
                    refusal(block)
                    continue
                runner = runners[record.assigned["arm"]]
                with lock(record.directory, "attempt.lock"):
                    dispatch = Attempt(record.directory)
                    dispatch.stage("pre_attach", producer="main_coordinator")
                    dispatch.process(os.getpid(), "coordinator")
                    if (dispatch.observation_failed or dispatch.timeline_failed
                            or dispatch.c03_failed or dispatch.tools_failed):
                        dispatch.finish("held", "MEDICION_STORAGE_UNAVAILABLE")
                        refusal(retry_fields("MEDICION_STORAGE_UNAVAILABLE", record.assigned["recovery"]["check"]))
                        failed = True
                        continue
                try:
                    status = wait_runner([runner, "--measurement-attempt", str(directory / name), "--run-id", name],
                                         DISPATCH_TIMEOUT)
                except subprocess.TimeoutExpired:
                    failed = True
                    active = name
                    block = retry_fields("RUNNER_DISPATCH_DEADLINE", recovery, retry_after=1)
                    refusal(block)
                    write_record(record.directory / "dispatch-deadline.json", block)
                    try:
                        finalize_missing(record.directory, "timeout", block["reason"], retry=block)
                    except BlockingIOError:
                        # The runner owns this assignment. Recovery may close it
                        # after the lock is released.
                        pass
                    continue
                except OSError as error:
                    status = None
                    outcome, reason = "crash", type(error).__name__
                else:
                    outcome = {1: "refused", 4: "held", 124: "timeout"}.get(status, "crash")
                    reason = "TOOLS_TRANSACTION_PENDING" if status == 4 else f"RUNNER_EXIT_{status}_WITHOUT_TERMINAL"
                terminal = finalize_missing(record.directory, outcome, reason)
                failed |= status != 0
                if status == 4 or terminal["reason"] in PENDING_REASONS:
                    block = retry_fields("TOOLS_TRANSACTION_PENDING",
                                         terminal["next_command"] or record.assigned["recovery"]["replay"],
                                         retry_after=terminal["retry_after"])
                if status != 0 or terminal["outcome"] != "ok":
                    fields = {key: terminal[key] for key in ("reason", "retry_after", "next_command")}
                    if block is not None:
                        fields = block
                    elif terminal["outcome"] == "ok":
                        fields = retry_fields(f"RUNNER_EXIT_{status}", record.assigned["recovery"]["check"])
                    refusal(fields)
                elif any(not isinstance(terminal.get(field), str) or not terminal[field] or terminal[field] in seen
                         for field, seen in custody.items()):
                    failed = True
                    refusal(retry_fields("MEDICION_ATTEMPT_CUSTODY_REUSED",
                                         record.assigned["recovery"]["check"]))
                else:
                    for field, seen in custody.items():
                        seen.add(terminal[field])
        finally:
            for name, record in records.items():
                if name != active:
                    finalize_missing(record.directory, "held", "PAIR_NOT_DISPATCHED_OR_INTERRUPTED")
    return int(failed or not all_ok(records))


def loaded_tools(site, identity):
    pins = identity["pins"]
    owner = site["owner"]
    signer = owner["tools_signer"]
    if (pins["socket"] != owner["socket_path"] or pins["host_id"] != owner["host_id"]
            or pins["profile_sha256"] != site["profile_sha256"]
            or pins["tools_signer"] != {key: signer[key] for key in ("iss", "kid")}):
        raise ValueError("MEDICION_LIVE_SITE_MISMATCH")
    revision = site.get("tools_revision")
    if not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision):
        raise ValueError("MEDICION_LIVE_TOOLS_REVISION_MISMATCH")
    process, invocation, reply = tools_identity(Path(pins["socket"]), service_reply=True)
    if ((process, invocation) != (pins["tools_process"], pins["tools_invocation_id"])
            or not isinstance(reply, dict) or reply.get("schema") != "vp.fc_service_identity/v1"
            or reply.get("ready") is not True or reply.get("auth_mode") != "same_user"
            or reply.get("host_id") != pins["host_id"] or reply.get("boot_id") != identity["boot_id"]
            or reply.get("signer") != {**pins["tools_signer"], "alg": "Ed25519"}):
        raise ValueError("MEDICION_LIVE_TOOLS_IDENTITY_MISMATCH")
    if reply.get("revision") != revision:
        raise ValueError("MEDICION_LIVE_TOOLS_REVISION_MISMATCH")
    fields = ("schema", "ready", "auth_mode", "host_id", "boot_id", "signer", "revision")
    return {"process": process, "invocation": invocation, "reply": selected(reply, fields)}


def live_rows(stream, start, end):
    stream.seek(start)
    while (offset := stream.tell()) < end:
        row = stream.readline(min(end - offset, LIVE_ROW_LIMIT + 1))
        if not row:
            raise ValueError("MEDICION_LIVE_LOG_TRUNCATED")
        if len(row) > LIVE_ROW_LIMIT:
            while not row.endswith(b"\n") and (position := stream.tell()) < end:
                row = stream.readline(min(end - position, LIVE_ROW_LIMIT + 1))
                if not row:
                    raise ValueError("MEDICION_LIVE_LOG_TRUNCATED")
            continue
        if not row.endswith(b"\n"):
            continue
        try:
            value = decode(row)
        except (ValueError, RecursionError):
            continue
        if isinstance(value, dict):
            yield offset, value


def live_markers(stream, start, end, assignments):
    joins = {entry["join_id"] for entry in assignments}
    starts, ends, runs = {}, {}, {}
    fields = ("event", "run", "resource", "front")
    # Find the invocation IDs first so earlier duplicates also count, and
    # retain only the required rows regardless of unrelated traffic volume.
    for offset, row in live_rows(stream, start, end):
        attempts = row.get("attempts")
        join = attempts.get("n1") if isinstance(attempts, dict) else None
        if (row.get("event") != "LIVE_START" or not isinstance(join, str) or join not in joins
                or attempts != {"n1": join}):
            continue
        run = row.get("run")
        if not isinstance(run, str) or not run or run in runs or join in starts:
            raise ValueError("MEDICION_LIVE_MARKER_IDENTITY_INVALID")
        runs[run] = offset
        starts[join] = offset, {key: row.get(key) for key in (*fields, "attempts")}
    for offset, row in live_rows(stream, start, end):
        run = row.get("run")
        if not isinstance(run, str) or run not in runs:
            continue
        event = row.get("event")
        if event == "LIVE_START" and offset != runs[run]:
            raise ValueError("MEDICION_LIVE_MARKER_IDENTITY_INVALID")
        if event == "LIVE_END":
            if run in ends:
                raise ValueError("MEDICION_LIVE_MARKER_IDENTITY_INVALID")
            ends[run] = offset, {key: row.get(key) for key in (*fields, "status")}
    if starts.keys() != joins or ends.keys() != runs.keys():
        raise ValueError("MEDICION_LIVE_MARKERS_MISSING")
    return [row for _, row in sorted((*starts.values(), *ends.values()))]


def live_evidence(directory, assignments, markers, site, start_ns, end_ns):
    owner = site["owner"]
    signer = owner["tools_signer"]
    key = load_pem_public_key(private_read(signer["key_path"], public=True))
    contract = Contract(owner["contract_root"])
    attempts = []
    for entry in assignments:
        name = entry["join_id"]
        record = Attempt(directory / name)
        terminal = read(record.terminal)
        debit = read(record.tools_evidence / "debit.json")
        profile = read(record.tools_evidence / "profile.json")
        guest = read(record.tools_evidence / "guest-output-10.json")
        receipt = contract.validate("release_receipt", debit["receipt"])
        verify_signature(receipt, signer["iss"], signer["kid"], key)
        started, = (row for row in markers if row.get("event") == "LIVE_START"
                    and row.get("attempts") == {"n1": name})
        ended, = (row for row in markers if row.get("event") == "LIVE_END" and row.get("run") == started["run"])
        if (terminal["outcome"] != "ok" or terminal["build"] != entry["identity"]["build"]
                or terminal["join_id"] != name or debit["join_id"] != name
                or debit["authority_attempt_id"] != receipt["attempt_id"]
                or terminal["authority_attempt_id"] != receipt["attempt_id"]
                or terminal["capsule_id"] != receipt["slot_id"] or debit["capsule_id"] != receipt["slot_id"]
                or guest["vm_incarnation"] != terminal["vm_incarnation"] or guest["join_id"] != name
                or guest["operation"] != "SUMSQ" or guest["input"] != 10
                or guest["guest_result"] != 385 or guest["host_expected"] != 385
                or terminal["release_receipt_id"] != receipt["receipt_id"]
                or receipt["profile_sha256"] != site["profile_sha256"] or receipt["backend"] != "firecracker"
                or digest(profile["profile"]) != receipt["profile_sha256"]
                or receipt["host_id"] != owner["host_id"] or receipt["boot_id"] != terminal["boot_id"]
                or receipt["release_basis"] != "reaped" or receipt["disposition"] != "released"
                or not start_ns <= int(receipt["released_mono_ns"]) <= debit["t_mono_ns"] <= end_ns
                or ended.get("status") != "completed" or markers.index(started) >= markers.index(ended)
                or any(row.get("resource") != "fc" or row.get("front") != "MAIN" for row in (started, ended))):
            raise ValueError("MEDICION_LIVE_ATTEMPT_EVIDENCE_MISMATCH")
        attempts.append({"join_id": name, "arm": entry["fields"]["arm"], "live_start": started, "live_end": ended,
                         "guest_result": guest["guest_result"], "image": profile["profile"]["image"],
                         "profile_sha256": receipt["profile_sha256"], "debit_id": receipt["receipt_id"],
                         "debit_sha256": digest(receipt)})
    edge_order = [edge for attempt in attempts for edge in (attempt["live_start"], attempt["live_end"])]
    order = [markers.index(row) for row in edge_order]
    if any(first >= second for first, second in zip(order, order[1:])):
        raise ValueError("MEDICION_LIVE_MARKERS_OUT_OF_ORDER")
    return attempts


def accept_live(directory, runners, n, site_path):
    if n <= 0 or n % 2:
        raise ValueError("Live acceptance requires complete ABBA blocks")
    site = read(site_path)
    identities = {arm: describe(runner) for arm, runner in runners.items()}
    # Validate the common workload before querying or dispatching either build.
    plan(identities, n, "preflight")
    identity = identities["A"]
    tools = loaded_tools(site, identity)
    live = Path(site["owner"]["contract_root"]) / "LIVE_LINES.jsonl"
    with live.open("rb") as stream:
        start = stream.seek(0, os.SEEK_END)
        start_ns = time.monotonic_ns()
        status = run(directory, runners, n, identities=identities)
        if status:
            return status
        end_ns = time.monotonic_ns()
        snapshot = os.fstat(stream.fileno())
        if not os.path.samestat(snapshot, live.stat()):
            raise ValueError("MEDICION_LIVE_LOG_REPLACED")
        if snapshot.st_size < start:
            raise ValueError("MEDICION_LIVE_LOG_TRUNCATED")
        assignments = read(directory / "plan.json")
        markers = live_markers(stream, start, snapshot.st_size, assignments)
    if loaded_tools(site, identity) != tools:
        raise ValueError("MEDICION_LIVE_TOOLS_CHANGED")
    try:
        attempts = live_evidence(directory, assignments, markers, site, start_ns, end_ns)
    except (InvalidSignature, KeyError, TypeError, ValidationError) as error:
        raise ValueError("MEDICION_LIVE_EVIDENCE_INVALID") from error
    write_record(directory / "live-acceptance.json", {"tools": tools, "attempts": attempts})
    return 0


def recover(directory):
    if not (directory / "plan.json").is_file():
        raise ValueError("MEDICION_PLAN_UNAVAILABLE")
    busy = False
    try:
        with lock(directory, "run.lock"):
            for record in materialize(directory).values():
                try:
                    deadline = record.directory / "dispatch-deadline.json"
                    if deadline.is_file():
                        retry = read(deadline)
                        finalize_missing(record.directory, "held", "RUNNER_DISPATCH_DEADLINE", retry=retry)
                    else:
                        saved = record.assigned.get("recovery", {})
                        command = saved.get("recover") or saved.get("check") or recover_command(directory)
                        retry = retry_fields("COORDINATOR_INTERRUPTED", command)
                        finalize_missing(record.directory, "held", retry["reason"], retry=retry)
                except BlockingIOError:
                    busy = True
    except BlockingIOError:
        busy = True
    if busy:
        refusal(retry_fields("MEDICION_RUN_STILL_OWNED", recover_command(directory), retry_after=1))
    return int(busy)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--build-x", type=Path)
    parser.add_argument("--build-y", type=Path)
    parser.add_argument("--attempts-per-build", type=int)
    parser.add_argument("--recover", action="store_true")
    parser.add_argument("--accept-live", type=Path, metavar="R7_SITE")
    args = parser.parse_args()
    os.umask(0o077)
    directory = args.output.resolve()
    if args.recover:
        if any(value is not None for value in (args.build_x, args.build_y, args.attempts_per_build, args.accept_live)):
            parser.error("--recover takes only --output")
    elif any(value is None for value in (args.build_x, args.build_y, args.attempts_per_build)):
        parser.error("Supply --build-x, --build-y and --attempts-per-build")
    try:
        if args.recover:
            return recover(directory)
        runners = {"A": args.build_x.resolve(strict=True), "B": args.build_y.resolve(strict=True)}
        if args.accept_live is not None:
            return accept_live(directory, runners, args.attempts_per_build, args.accept_live.resolve(strict=True))
        return run(directory, runners, args.attempts_per_build)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        reason = str(error) if isinstance(error, ValueError) else type(error).__name__
        if args.accept_live is not None:
            retry_output = directory.with_name(directory.name + "-retry") if directory.exists() else directory
            command = shlex.join([sys.executable, "-I", "-B", str(Path(__file__).resolve()),
                                  "--build-x", str(args.build_x), "--build-y", str(args.build_y),
                                  "--attempts-per-build", str(args.attempts_per_build), "--output", str(retry_output),
                                  "--accept-live", str(args.accept_live)])
        elif args.recover or (directory / "plan.json").is_file():
            command = recover_command(directory)
        elif isinstance(error, (subprocess.CalledProcessError, subprocess.TimeoutExpired)):
            command = shlex.join(error.cmd)
        else:
            command = shlex.join([str(args.build_x), "--describe"]) + " && " + shlex.join(
                [str(args.build_y), "--describe"])
        refusal(retry_fields(reason, command))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
