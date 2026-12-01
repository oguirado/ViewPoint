# SPDX-License-Identifier: AGPL-3.0-only
"""Arm P functional checks, calm-window preflight and timed qualification."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import stat
import subprocess
import sys
import time
from tempfile import TemporaryDirectory
from threading import Barrier, Event, current_thread
import unittest
from unittest.mock import patch

DIRECT = Path(__file__).resolve().parents[2]
CONTRACT = DIRECT / "contracts/vp-toro-1/v1"
NATIVE = DIRECT / "native/telemetry"


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def accepted_scope(probe, run):
    reference = probe.begin()
    accepted = False
    try:
        result = run()
        accepted = result
        return result
    finally:
        probe.end(reference, accepted=accepted)


def validate_capture(rows, fixture, validator, oracle):
    """Apply the pinned contract reader and reconcile each ViewPoint scope."""
    count = oracle.validate_capture(rows, fixture, validator)
    open_scopes = {}
    completed = {}
    expected = {}
    for pid, emitter in fixture["emitters"].items():
        if "viewpoint" in emitter["components"]:
            for thread, account in emitter["producers"].items():
                require(account["unclosed_scopes"] == 0, "unclosed observation")
                expected[(int(pid), int(thread))] = account["complete_scopes"]

    for row in rows:
        if row["kind"] != "event" or row["component"] != "viewpoint":
            continue
        require(row["toro_session"] == fixture["toro_session"], "foreign Toro session")
        producer = (row["process_id"], row["thread"])
        if row["operation"] == "observe":
            require(producer not in open_scopes and row["reference"] == row["sequence"],
                    "invalid observation open")
            open_scopes[producer] = row["reference"]
        else:
            require(row["operation"] in ("receipt", "refuse") and
                    producer in open_scopes and open_scopes[producer] == row["reference"],
                    "observation close mismatch")
            del open_scopes[producer]
            completed[producer] = completed.get(producer, 0) + 1

    require(not open_scopes and completed == expected, "unreconciled observations")
    return count


def collect(directory, fixture, oracle):
    rows = oracle.decode_rows((directory / "events.jsonl").read_bytes())
    raw_causes = (directory / "causes.jsonl").read_bytes()
    fixture["causes"] = oracle.decode_rows(raw_causes) if raw_causes else []
    events = [row for row in rows if row["kind"] == "event"]
    if events:
        def timestamp(row):
            return row["timestamp_ns"]

        start = min(events, key=timestamp)
        stop = max(events, key=timestamp)
        fixture["joined_scope"] = {
            name: {key: row[key] for key in ("process_id", "thread", "sequence")}
            for name, row in (("start", start), ("stop", stop))
        }
    return rows, fixture


def assert_rejected(check, reason):
    try:
        check()
    except ValueError as error:
        require(str(error) == reason, f"expected {reason}, got {error}")
        return str(error)
    raise ValueError(f"accepted invalid capture: {reason}")


def atspi_trial(probe, fixture, label, state):
    test = fixture.ExecutorTests()
    test.setUp()
    test.bus.states[fixture.BUTTON] = fixture.ENABLED_BIT | state
    result = {}

    def action():
        observation = test.observe()
        reply, after = test.act(observation)
        result.update(state=label, code=reply["code"],
                      dispatches=sum(event[0] == "DoAction" for event in test.bus.trace),
                      reread=after is not None and
                      after["observation_id"] != observation["observation_id"])
        return reply["code"] == "OK"

    try:
        accepted_scope(probe, action)
    finally:
        test.receiver.detach(test.session["session_id"])
    return result


def atspi_workload(probe, fixture, scratch):
    """Run the existing executor on the same AT-SPI transport fixture in each mode."""
    with patch.object(fixture, "HERE", scratch):
        return [atspi_trial(probe, fixture, label, state) for label, state in
                (("SELECTED", fixture.SELECTED_BIT), ("SENSITIVE", fixture.SENSITIVE_BIT))]


def check_atspi(result):
    require(result == [
        {"state": "SELECTED", "code": "ATSPI_ACTION_UNQUALIFIED", "dispatches": 0, "reread": False},
        {"state": "SENSITIVE", "code": "OK", "dispatches": 1, "reread": True},
    ], "AT-SPI state attribution")


def monotonic_ns():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC)


def measure_outer(work):
    start = monotonic_ns()
    result = work()
    return start, monotonic_ns(), result


def delay_control(start_capture, validator, oracle):
    def trial(name, delay_ns):
        directory, capture = start_capture(name, 8)
        with capture:
            probe = capture.register()
            capture.start()
            receipt = []

            def work():
                before = monotonic_ns()
                if delay_ns:
                    time.sleep(delay_ns / 1_000_000_000)
                receipt.extend((before, monotonic_ns()))
                return True

            start, stop, verified = measure_outer(lambda: accepted_scope(probe, work))
            probe.stop()
            rows, fixture = collect(directory, capture.finish(), oracle)
        require(verified and validate_capture(rows, fixture, validator, oracle) == 2 and
                [row["operation"] for row in rows[:-1]] == ["observe", "receipt"],
                "delay trial did not record verified work")
        opened, closed = (row["timestamp_ns"] for row in rows[:-1])

        def check(end):
            require(start <= opened <= receipt[0] <= receipt[1] <= closed <= end,
                    "outer stop missed synchronous receipt")

        check(stop)
        early = assert_rejected(lambda: check(receipt[0]), "outer stop missed synchronous receipt")
        require(receipt[1] - receipt[0] >= delay_ns, "planted delay did not run")
        return {"outer_ns": stop - start, "receipt_ns": receipt[1] - receipt[0],
                "native_scope_ns": closed - opened, "early_stop": early}

    delay_ns = 50_000_000
    baseline = trial("delay-baseline", 0)
    planted = trial("delay-planted", delay_ns)
    require(planted["outer_ns"] > baseline["outer_ns"], "independent interval missed delay")
    return {"clock": "CLOCK_MONOTONIC", "requested_delay_ns": delay_ns,
            "baseline": baseline, "planted": planted}


def compile_library(scratch, mode):
    library = scratch / (mode + ".so")
    flags = ("-DVP_PROBE_COMPILED_OUT",) if mode == "compiled_out" else ()
    repo = DIRECT.parents[1]
    command = ["cc", "-std=c11", "-O2", "-g0", "-Wall", "-Wextra", "-Werror", "-pedantic",
               "-fPIC", "-shared", "-pthread", *flags, str((NATIVE / "recorder.c").relative_to(repo)),
               "-o", str(library)]
    process = subprocess.run(command, cwd=repo, check=True, timeout=30)
    return library, {"argv": [*command[:-1], library.name], "rc": process.returncode,
                     "sha256": sha256(library.read_bytes()).hexdigest()}


def wait_for(event):
    require(event.wait(5), "offline control synchronization failed")


def account_of(fixture):
    emitter, = fixture["emitters"].values()
    account, = emitter["producers"].values()
    return account


def dropped_close(start_capture, validator, oracle):
    directory, capture = start_capture("dropped-close", 2)
    opened, release, drained, recovered = (Event() for _ in range(4))
    drain = capture._drain

    def staged_drain(rows, causes, batch):
        count = drain(rows, causes, batch)
        sequence = sum(capture._sequence.values())
        if sequence == 1 and not release.is_set():
            opened.set()
            wait_for(release)
        if sequence >= 3:
            drained.set()
        if sequence >= 5:
            recovered.set()
        return count

    with capture, patch.object(capture, "_drain", staged_drain):
        probe = capture.register()
        first = probe.begin()
        require(first == 1, "initial observe missing")
        capture.start()
        try:
            wait_for(opened)
            require(probe.end(first, accepted=True), "initial receipt missing")
            second = probe.begin()
            require(second == 3 and not probe.end(second, accepted=True),
                    "closing boundary did not saturate")
        finally:
            release.set()
        wait_for(drained)
        third = probe.begin()
        require(third == 4 and probe.end(third, accepted=True), "producer wedged after drain")
        wait_for(recovered)
        require(probe.begin() == 6, "missing final deliberately open scope")
        probe.stop()
        rows, fixture = collect(directory, capture.finish(), oracle)
    account = account_of(fixture)
    require(account == {"calls": 7, "admitted": 6, "ring_drops": 1,
                        "unregistered_drops": 0, "invalid_drops": 0, "drops": 1,
                        "complete_scopes": 2, "unclosed_scopes": 2} and not rows[-1]["final"],
            "closing drop accounting")
    return {"accounting": account, "verdict": assert_rejected(
        lambda: validate_capture(rows, fixture, validator, oracle), "telemetry loss")}


def drop_counters(start_capture, validator, oracle):
    directory, capture = start_capture("drop-counters", 4)
    with capture, ThreadPoolExecutor(max_workers=1) as pool:
        probe = capture.register()
        ref = probe.begin()
        require(ref == 1 and pool.submit(probe.begin).result(timeout=5) == 0,
                "foreign begin was accepted")
        require(probe.begin() == 0 and not probe.end(ref + 1, accepted=True),
                "invalid begin/end was accepted")
        require(probe.end(ref, accepted=True), "valid close no longer accepted")
        probe.stop()
        capture.start()
        rows, fixture = collect(directory, capture.finish(), oracle)
    account = account_of(fixture)
    require(account == {"calls": 5, "admitted": 2, "ring_drops": 0, "unregistered_drops": 1,
                        "invalid_drops": 2, "drops": 3, "complete_scopes": 1, "unclosed_scopes": 0},
            "native drop counters did not reconcile")
    return {"accounting": account, "verdict": assert_rejected(
        lambda: validate_capture(rows, fixture, validator, oracle), "telemetry loss")}


def lifetime_control(start_capture, native):
    class Unwind(Exception):
        pass

    _, capture = start_capture("unwind", 4)
    registered, enter_call, selected, release = (Event() for _ in range(4))
    destroyed = []
    begin, destroy = native.library.vp_probe_begin, native.library.vp_probe_destroy

    def pause_begin(handle):
        selected.set()
        wait_for(release)
        require(handle not in destroyed, "capture destroyed an in-flight handle")
        return begin(handle)

    def track_destroy(handle):
        destroyed.append(handle)
        destroy(handle)

    def produce():
        probe = capture.register()
        registered.set()
        wait_for(enter_call)
        require(probe.begin() == 1 and probe.handle is None, "probe lifetime or revocation")

    with (patch.object(native.library, "vp_probe_begin", pause_begin),
          patch.object(native.library, "vp_probe_destroy", track_destroy),
          ThreadPoolExecutor(max_workers=1) as pool):
        try:
            with capture:
                producer = pool.submit(produce)
                wait_for(registered)
                capture.start()
                enter_call.set()
                wait_for(selected)
                raise Unwind
        except Unwind:
            require(not destroyed, "capture destroyed an in-flight handle")
        finally:
            enter_call.set()
            release.set()
        producer.result(timeout=5)
        require(len(destroyed) == 1, "retired allocation was not reclaimed exactly once")
    return "started capture unwound during a loaded C call; revoked and reclaimed after return"


def registration_control(start_capture):
    _, capture = start_capture("registration-race", 4)
    reached_affinity, release, ready, start_attempt = (Event() for _ in range(4))
    affinity = os.sched_getaffinity
    lock = capture._lock

    class ObservedLock:
        def __enter__(self):
            if current_thread().name == "vp-register_1":
                start_attempt.set()
            lock.acquire()

        def __exit__(self, *_):
            lock.release()

    def pause_affinity(pid):
        if current_thread().name.startswith("vp-register") and not release.is_set():
            reached_affinity.set()
            wait_for(release)
        return affinity(pid)

    def produce():
        probe = capture.register()
        accepted_scope(probe, lambda: True)
        probe.stop()
        ready.set()

    with (capture, patch.object(capture, "_lock", ObservedLock()),
          patch.object(os, "sched_getaffinity", pause_affinity),
          ThreadPoolExecutor(max_workers=2, thread_name_prefix="vp-register") as pool):
        producer = pool.submit(produce)
        try:
            wait_for(reached_affinity)
            # Registration is paused after checking the roster. A start or exit
            # must acquire this same lock before it can observe or seal the roster.
            acquired = lock.acquire(blocking=False)
            if acquired:
                lock.release()
            require(not acquired, "register exposed a partially admitted roster")
            starter = pool.submit(capture.start)
            wait_for(start_attempt)
            require(not starter.done(), "start crossed an in-flight registration")
        finally:
            release.set()
        starter.result(timeout=5)
        wait_for(ready)
        producer.result(timeout=5)
        require(account_of(capture.finish())["complete_scopes"] == 1, "started with an incomplete roster")
    return "start waited for registration paused after its roster check"


def run(scratch, git_sha):
    sys.path[:0] = [str(DIRECT / "channel/atspi/tests"), str(CONTRACT / "tests")]
    import recorder
    import test_atspi
    import test_contract
    from jsonschema import Draft202012Validator

    validator = Draft202012Validator(json.loads((CONTRACT / "candidate.schema.json").read_bytes()))
    builds = {}
    for mode in ("compiled_in", "compiled_out"):
        path, builds[mode] = compile_library(scratch, mode)
        builds[mode]["library"] = recorder.Recorder(path)
    native = builds["compiled_in"].pop("library")
    stripped = builds["compiled_out"].pop("library")
    require(native.compiled_in and not stripped.compiled_in, "wrong build modes")
    require(native.library.vp_probe_create(3) is None and
            stripped.library.vp_probe_create(8) is None, "ring allocation mode guard")

    dormant = native.dormant()
    compiled_out = stripped.dormant()
    require(dormant.begin() == compiled_out.begin() == 0, "dormant probes recorded")
    disabled_work = atspi_workload(dormant, test_atspi, scratch)
    out_work = atspi_workload(compiled_out, test_atspi, scratch)
    check_atspi(disabled_work)
    check_atspi(out_work)

    def start_capture(name, capacity, *, registered=1):
        directory = scratch / name
        directory.mkdir(mode=0o700)
        return directory, recorder.Capture(native, directory, git_sha, capacity=capacity,
                                            toro_session=registered)

    directory, capture = start_capture("nominal", 8)
    with capture:
        probe = capture.register()
        capture.start()
        enabled_work = atspi_workload(probe, test_atspi, scratch)
        check_atspi(enabled_work)
        require(enabled_work == disabled_work == out_work, "instrument changed verified work")
        with patch("channel.atspi._SENSITIVE", test_atspi.SELECTED_BIT):
            swapped = assert_rejected(lambda: check_atspi(atspi_workload(dormant, test_atspi, scratch)),
                                      "AT-SPI state attribution")
        probe.stop()
        rows, fixture = collect(directory, capture.finish(), test_contract)
    count = validate_capture(rows, fixture, validator, test_contract)
    require(count == 4 and [row["operation"] for row in rows[:-1]] ==
            ["observe", "refuse", "observe", "receipt"], "nominal scopes not attributed")
    nominal = next(iter(next(iter(fixture["emitters"].values()))["producers"].values()))
    require(nominal["complete_scopes"] == 2 and nominal["calls"] == 4, "nominal producer accounting")
    for path in directory.iterdir():
        require(stat.S_IMODE(path.stat().st_mode) == 0o600, "non-private capture sink")

    controls = {"delay": delay_control(start_capture, validator, test_contract), "atspi_swapped_bits": swapped}
    mutants = (
        ("foreign_session", "session_id", "00000000-0000-4000-8000-000000000002", "foreign row"),
        ("foreign_pid", "process_id", rows[0]["process_id"] + 1, "foreign row"),
        ("foreign_component", "component", "local", "unexpected component or producer"),
        ("foreign_sha", "git_sha", "f" * 40, "emitter attribution mismatch"),
        ("foreign_toro_session", "toro_session", 2, "foreign Toro session"),
        ("foreign_thread", "thread", rows[0]["thread"] + 1, "unexpected component or producer"),
    )
    for name, field, replacement, reason in mutants:
        altered = deepcopy(rows)
        altered[0][field] = replacement
        if field == "component":
            altered[0]["operation"] = "reserve"
        controls[name] = assert_rejected(
            lambda: validate_capture(altered, fixture, validator, test_contract), reason)
    controls["missing_final"] = assert_rejected(
        lambda: validate_capture(rows[:-1], fixture, validator, test_contract), "missing final close")
    mismatched = deepcopy(rows)
    mismatched[1]["reference"] += 1
    controls["wrong_scope_close"] = assert_rejected(
        lambda: validate_capture(mismatched, fixture, validator, test_contract), "observation close mismatch")

    directory, capture = start_capture("overflow", 2)
    with capture:
        probe = capture.register()
        # Delay consumer admission until the first scope fills the ring.
        require(accepted_scope(probe, lambda: True), "overflow workload")
        require(probe.begin() == 0, "saturation was not observed")
        probe.stop()
        capture.start()
        overflow_rows, overflow_fixture = collect(directory, capture.finish(), test_contract)
    controls["overflow"] = assert_rejected(
        lambda: validate_capture(overflow_rows, overflow_fixture, validator, test_contract), "telemetry loss")
    overflow = next(iter(next(iter(overflow_fixture["emitters"].values()))["producers"].values()))
    require((overflow["calls"], overflow["admitted"], overflow["ring_drops"]) == (3, 2, 1),
            "overflow accounting")
    controls["dropped_close"] = dropped_close(start_capture, validator, test_contract)
    controls["drop_counters"] = drop_counters(start_capture, validator, test_contract)
    controls["capture_lifetime"] = lifetime_control(start_capture, native)
    controls["registration_race"] = registration_control(start_capture)

    directory, capture = start_capture("unclosed", 2)
    with capture:
        probe = capture.register()
        require(probe.begin() > 0, "unclosed contrast did not start")
        probe.stop()
        capture.start()
        unclosed_rows, unclosed_fixture = collect(directory, capture.finish(), test_contract)
    controls["unclosed_scope"] = assert_rejected(
        lambda: validate_capture(unclosed_rows, unclosed_fixture, validator, test_contract), "missing final close")
    unclosed = next(iter(next(iter(unclosed_fixture["emitters"].values()))["producers"].values()))
    require(unclosed["unclosed_scopes"] == 1 and unclosed["complete_scopes"] == 0,
            "unclosed scope accounting")

    directory, capture = start_capture("concurrent", 8)
    with capture, ThreadPoolExecutor(max_workers=2) as pool:
        ready = Barrier(3, timeout=5)
        start = Barrier(3, timeout=5)

        def produce():
            probe = capture.register()
            ready.wait()
            start.wait()
            accepted_scope(probe, lambda: True)
            accepted_scope(probe, lambda: False)
            probe.stop()

        workers = [pool.submit(produce) for _ in range(2)]
        ready.wait()
        capture.start()
        start.wait()
        for worker in workers:
            worker.result(timeout=5)
        combined, roster = collect(directory, capture.finish(), test_contract)
    combined_count = validate_capture(combined, roster, validator, test_contract)
    require(combined_count == 8 and sum(row.get("operation") == "refuse" for row in combined) == 2,
            "multi-producer replay")

    handle = native.library.vp_probe_create(2)
    require(handle, "ring wrap setup")
    try:
        ring = (recorder._Event * 2)()
        probe = recorder.Probe(native.library, handle)
        for index in range(4):
            accepted_scope(probe, lambda: True)
            require(native.library.vp_probe_read(handle, None, len(ring)) == 0 and
                    native.library.vp_probe_read(handle, ring, 0) == 0, "invalid drain consumed events")
            require(native.library.vp_probe_read(handle, ring, len(ring)) == len(ring) and
                    [event.sequence for event in ring] == [2 * index + 1, 2 * index + 2],
                    "ring wrap overwrote an event")
        probe.stop()
        require(probe._account()["admitted"] == 8, "ring wrap accounting")
    finally:
        native.library.vp_probe_destroy(handle)

    cases = unittest.TestSuite(test_atspi.ExecutorTests(name) for name in (
        "test_action_rereads_and_marks_both_snapshots_polling_only",
        "test_action_requires_enabled_and_sensitive_at_preflight_and_dispatch",
        "test_mutant_treating_selected_as_sensitive_is_killed",
    ))
    cases.addTest(test_atspi.StateTypeTests("test_state_type_table_matches_installed_typelib"))
    cases.addTest(test_atspi.TransportTests("test_persistent_connection_uses_the_provisioned_bus"))
    with patch.object(test_atspi, "HERE", scratch):
        regressions = unittest.TextTestRunner(verbosity=2).run(cases)
    require(regressions.wasSuccessful() and not regressions.skipped, "existing AT-SPI regressions failed")
    return {"evidence": "MEASURED", "status": "PASS_OFFLINE", "timed_qualification": "NOT-DONE",
            "builds": builds, "nominal_events": count, "nominal_cause_entries": len(fixture["causes"]),
            "concurrent_producers": 2, "concurrent_events": combined_count, "wrap_events": 8,
            "nominal_accounting": nominal, "overflow_accounting": overflow,
            "unclosed_accounting": unclosed, "base_git_sha": git_sha,
            "atspi": enabled_work, "nominal_operations": [row["operation"] for row in rows[:-1]],
            "existing_atspi_tests": regressions.testsRun, "controls": controls}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scratch", type=Path, required=True, help="owned parent for disposable work")
    parser.add_argument("--git-sha", required=True)
    parser.add_argument("--mode", choices=("offline", "timed", "auto"), default="offline")
    parser.add_argument("--preflight", action="store_true", help="inspect admission without acquiring work")
    parser.add_argument("--registration", type=Path)
    parser.add_argument("--registration-sha256")
    parser.add_argument("--timed-receipt", type=Path, help="fresh append-only slot journal under scratch")
    args = parser.parse_args()
    inherited = {"DISPLAY", "WAYLAND_DISPLAY", "AT_SPI_BUS_ADDRESS", "DBUS_SESSION_BUS_ADDRESS",
                 "XAUTHORITY"} & os.environ.keys()
    if inherited:
        parser.error("qualification requires an unset display and private bus environment: " +
                     ", ".join(sorted(inherited)))
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.path.insert(0, str(NATIVE))
    import timed
    from recorder import SESSION_ENV, SESSION_PATTERN, SHA_PATTERN

    if not args.preflight and re.fullmatch(SESSION_PATTERN, os.environ.get(SESSION_ENV, "")) is None:
        parser.error("missing or invalid TORO_TELEMETRIA_SESSION_ID")
    if re.fullmatch(SHA_PATTERN, args.git_sha) is None:
        parser.error("invalid git identity")
    contract = timed.frozen()
    protocol, arm = contract["protocol.json"], contract["arms/P.json"]
    preflight, registration = timed.admission(args, protocol, arm)
    if args.preflight or (args.mode == "timed" and preflight["status"] != "ADMITTED"):
        print(json.dumps({"calm_window": preflight, "timed_qualification": "NOT-DONE"}, sort_keys=True))
        return 0 if args.preflight else 3
    admitted = args.mode != "offline" and preflight["status"] == "ADMITTED"
    if admitted and (not args.timed_receipt or not args.timed_receipt.parent.resolve().is_relative_to(
            args.scratch.resolve())):
        parser.error("admitted timed run requires a fresh --timed-receipt under scratch")
    with TemporaryDirectory(prefix="vp-instrument-", dir=args.scratch) as directory:
        scratch = Path(directory)
        offline = scratch / "offline"
        if args.mode != "timed":
            offline.mkdir(mode=0o700)
            receipt = run(offline, args.git_sha)
        else:
            receipt = {}
        receipt["calm_window"] = preflight
        if admitted:
            fresh, _ = timed.admission(args, protocol, arm)
            receipt["timed_qualification"] = fresh["status"]
            flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC | os.O_NOFOLLOW
            with os.fdopen(os.open(args.timed_receipt, flags, 0o600), "w", encoding="utf-8") as journal:
                if fresh["status"] == "ADMITTED":
                    result = timed.run(args, scratch, protocol, arm, registration, fresh, journal)
                    receipt["timed_qualification"] = result["status"]
                else:
                    journal.write(json.dumps({"kind": "admission", **fresh}, sort_keys=True) + "\n")
    print(json.dumps(receipt, sort_keys=True))
    if admitted:
        return 0 if receipt["timed_qualification"] == "PASS" else 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
