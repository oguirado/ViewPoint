# SPDX-License-Identifier: AGPL-3.0-only
"""Run the pinned Wave P paired schedule against registered backend commands."""

from contextlib import contextmanager, nullcontext
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import re
import signal
import stat
import sys
import time

import calm_window
import command_workload
from qualify import (CONTRACT, DIRECT, accepted_scope, collect, compile_library, delay_control, measure_outer,
                     monotonic_ns, require, validate_capture)

PINS = {
    "protocol.json": "e15588738b66de320c02d9c1e28653fa00c362a29f529e6d25e8eb08125750ac",
    "arms/P.json": "ed0af7f99499f5a68b33589abcd215a0028ccb1f1d76d0842202149dd0fed126",
}
SHA256 = re.compile("[0-9a-f]{64}")
INPUT_MAX_BYTES = 32 << 20


def pinned(path, digest, *, maximum=INPUT_MAX_BYTES):
    require(isinstance(digest, str) and SHA256.fullmatch(digest), "missing exact SHA-256")
    with Path(path).open("rb") as stream:
        require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "input is not a regular file")
        raw = stream.read(maximum + 1)
    require(len(raw) <= maximum and sha256(raw).hexdigest() == digest, "registered input digest mismatch")
    return raw


def frozen():
    return {name: json.loads(pinned(CONTRACT / name, digest)) for name, digest in PINS.items()}


def registration(args, arm):
    require(args.registration and args.registration_sha256, "registered Wave P inputs are AUSENTE")
    raw = pinned(args.registration, args.registration_sha256)
    spec = json.loads(raw)
    require(spec["schema"] == "vp.wave-p.registration/v1" and
            spec["base_git_sha"] == args.git_sha, "foreign registration")
    session = spec["session_id"]
    require(re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", session)
            and os.environ.get("TORO_TELEMETRIA_SESSION_ID", session) == session, "foreign telemetry session")
    require(type(spec["toro_session"]) is int and 0 < spec["toro_session"] < 1 << 64,
            "missing Toro session identity")
    require(set(spec["profiles"]) == set(arm["profiles"]), "missing separate live/replay registrations")
    require(type(spec["calibration_scopes"]) is int and 1 <= spec["calibration_scopes"] <= 32768,
            "invalid calibration scope count")
    for name, profile in spec["profiles"].items():
        require(profile["backend"] and profile["inputs"] and profile["attempts"],
                "missing normal backend, pinned inputs or scheduled work")
        display = profile["display"]
        if name == "live":
            require(isinstance(display, str) and re.fullmatch(r":[0-9]+", display) and
                    int(display[1:]) >= 90, "registration contains an unsafe display")
        else:
            require(display is None, "replay requires an unset display")
        command_workload.check_registration(profile)
        for item in profile["inputs"].values():
            path = Path(item["path"]).resolve(strict=True)
            require(path.is_relative_to(args.scratch.resolve()) or path.is_relative_to(DIRECT.parents[1]),
                    "registered input is outside the worktree and receipt root")
        require(type(profile["slot_deadline_ns"]) is int and profile["slot_deadline_ns"] > 0 and
                len(profile["attempts"]) <= 32768, "invalid slot cap")
        keys = set()
        for attempt in profile["attempts"]:
            require(isinstance(attempt["id"], str) and attempt["id"] and
                    attempt["id"] not in keys and SHA256.fullmatch(attempt["receipt_sha256"]),
                    "invalid or duplicate attempt")
            keys.add(attempt["id"])
    return spec


def admission(args, protocol, arm, *, check_watcher=True):
    state = calm_window.inspect()
    receipt = {"status": "NOT-DONE", "evidence": state, "errors": []}
    spec = None
    try:
        spec = registration(args, arm)
    except (OSError, ValueError, KeyError, TypeError) as error:
        receipt["errors"].append(str(error))
    try:
        calm_window.exclusive(state)
        require(spec is not None, "host exclusion lease is AUSENTE")
        calm_window.sample(protocol, spec["lease"], state, monotonic_ns(), acquisition=check_watcher)
        require({str(tid): start for tid, start in state["threads"].items()} ==
                spec["lease"]["initial_threads"], "unexpected initial lease roster")
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        receipt["errors"].append(str(error))
    if not receipt["errors"]:
        receipt["status"] = "ADMITTED"
    return receipt, spec


def schedule(estimator):
    pilots = ("AB", "BA", "AB")
    require(len(pilots) == estimator["pilot_pairs"] and estimator["exclude_pilots"],
            "unsupported pilot schedule")
    orders = tuple(order for order in estimator["balanced_orders"]
                   for _ in range(estimator["balanced_orders"][order]))
    require(len(orders) == estimator["qualification_blocks_per_profile"], "unbalanced schedule")
    # Interleave the two orders deterministically without looking at results.
    midpoint = len(orders) // 2
    balanced = tuple(order for pair in zip(orders[:midpoint], orders[midpoint:]) for order in pair)
    require(len(balanced) == len(orders) and all(order in {"ABBA", "BAAB"} for order in balanced),
            "unsupported qualification order")
    return pilots, balanced


def interval(draws, confidence_pct):
    draws.sort()
    tail = (100 - confidence_pct) / 200

    def at(probability):
        index = (len(draws) - 1) * probability
        low = int(index)
        return draws[low] + (index - low) * (draws[min(low + 1, len(draws) - 1)] - draws[low])

    return [at(tail), at(1 - tail)]


def bootstrap(pools, estimator, statistic):
    require(len(pools) == estimator["qualification_blocks_per_profile"], "missing qualification block")
    candidate = statistic(pools)
    seeded = random.Random(estimator["seed"])
    draws = {key: [] for key in candidate}
    for _ in range(estimator["bootstrap_resamples"]):
        sampled = [pools[seeded.randrange(len(pools))] for _ in pools]
        for key, value in statistic(sampled).items():
            draws[key].append(value)
    return {key: {"estimate": candidate[key], "paired_interval":
                  interval(values, estimator["confidence_pct"])} for key, values in draws.items()}


def throughput_loss(rows):
    rates = {}
    for side in ("A", "B"):
        elapsed = sum(row["outer_ns"] for row in rows if row["side"] == side)
        verified = sum(row["verified_receipts"] for row in rows if row["side"] == side)
        require(elapsed > 0 and verified > 0, "unidentified throughput")
        rates[side] = verified / elapsed
    return 100 * (rates["A"] - rates["B"]) / rates["A"]


def score(blocks, protocol, *, dormant=False):
    def statistics(sampled):
        rows = [row for block in sampled for row in block]
        loss = throughput_loss(rows)
        if dormant:
            return {"compiled_out_loss_pct_vs_compiled_in_disabled": loss}
        enabled = [row for row in rows if row["side"] == "B"]
        complete = sum(row["calibration_scopes"] for row in enabled)
        elapsed = sum(row["attribution_outer_ns"] for row in enabled)
        require(complete > 0 and elapsed > 0, "unidentified enabled denominators")
        return {
            "scope_incremental_ns": sum(row["scope_incremental_ns"] for row in enabled) / complete,
            "instrument_share_pct": 100 * sum(row["instrument_attributable_ns"] for row in enabled) / elapsed,
            "verified_throughput_loss_pct": loss,
        }

    result = bootstrap(blocks, protocol["estimator"], statistics)
    if not dormant:
        for key, data in result.items():
            data["upper_max"] = protocol["budgets"][key]["upper_max"]
            data["pass"] = data["paired_interval"][1] <= data["upper_max"]
    return result


class EmptyProbe:
    """Matched Python call shape and successful reference, with no recording."""

    def begin(self):
        return 1

    def end(self, reference, *, accepted):
        return bool(reference)


class BoundaryClock:
    """Independent, disjoint timings of entry and exit on the producer thread."""

    def __init__(self, probe):
        self.probe = probe
        self.ns = 0

    def begin(self):
        start = monotonic_ns()
        result = self.probe.begin()
        self.ns += monotonic_ns() - start
        return result

    def end(self, reference, *, accepted):
        start = monotonic_ns()
        result = self.probe.end(reference, accepted=accepted)
        self.ns += monotonic_ns() - start
        return result


@contextmanager
def deadline(ns):
    def expired(*_):
        raise TimeoutError("slot missed frozen deadline")

    previous = signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, ns / 1_000_000_000)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def trial(probe, observer, attempts, results):
    def run():
        for attempt in attempts:
            outcome = {"id": attempt["id"], "status": "STARTED"}
            results.append(outcome)

            def verify():
                actual = observer.verify(attempt["id"])
                require(actual is None or (isinstance(actual, str) and SHA256.fullmatch(actual)),
                        "adapter did not return a canonical receipt digest")
                verified = actual == attempt["receipt_sha256"]
                outcome.update(status="VERIFIED" if verified else "UNVERIFIED", receipt_sha256=actual)
                return verified

            accepted_scope(probe, verify)

    start, stop, _ = measure_outer(run)
    return stop - start


def assert_private_display(profile, name, expected, boot_ns):
    display, pid = profile.display, profile.display_pid
    if name == "event-heavy replay":
        require(display is None and pid is None, "replay opened a display")
        return
    require(display == expected and type(pid) is int and pid > 0, "unowned or unsafe live display")
    proc = Path("/proc") / str(pid)
    fields = (proc / "stat").read_text().rsplit(")", 1)[1].split()
    require(proc.stat().st_uid == os.geteuid() and calm_window.cgroup_of(pid) == calm_window.cgroup_of("self")
            and (int(fields[19]) + 1) * 1_000_000_000 >= boot_ns * os.sysconf("SC_CLK_TCK"),
            "live display owner is foreign or predates acquisition")
    socket = Path("/tmp/.X11-unix") / ("X" + display[1:])
    info = socket.lstat()
    require(stat.S_ISSOCK(info.st_mode) and info.st_uid == os.geteuid(), "missing owned X socket")


def sample(protocol, lease):
    state = calm_window.sample(protocol, lease, calm_window.inspect(), monotonic_ns())
    factory_cpus = {cpu for group in state["factory"].values() for cpu in group["cpus"]}
    require(factory_cpus == calm_window.FACTORY_CPUS, "factory placement differs from frozen range")
    names = ("cpu_some_avg10_pct", "memory_full_avg10_pct", "io_full_avg10_pct")
    state.update({"psi_" + name: state["pressure"][name] for name in names})
    state.update(viewpoint_cpuset="16-19", factory_cpuset="0-15", factory_cgroups=state["factory"],
                 useful_work=calm_window.counter(Path(lease["useful_work"]["path"]),
                                                 lease["useful_work"]["key"]))
    return state


class Run:
    def __init__(self, args, scratch, protocol, spec, emit):
        import recorder
        from jsonschema import Draft202012Validator

        sys.path.insert(0, str(CONTRACT / "tests"))
        import test_contract

        self.args = args
        self.scratch = scratch
        self.protocol = protocol
        self.spec = spec
        self.lease = spec["lease"]
        self.emit = emit
        self.recorder = recorder
        self.oracle = test_contract
        self.validator = Draft202012Validator(json.loads((CONTRACT / "candidate.schema.json").read_bytes()))
        self.builds = {}
        self.recorders = {}
        for mode in ("compiled_in", "compiled_out"):
            path, self.builds[mode] = compile_library(scratch, mode)
            self.recorders[mode] = recorder.Recorder(path)
        require(self.recorders["compiled_in"].compiled_in and not self.recorders["compiled_out"].compiled_in,
                "wrong timed build modes")

    @contextmanager
    def probe(self, directory, mode, *, scope_count):
        directory.mkdir(mode=0o700)
        if mode != "enabled":
            yield self.recorders[mode].dormant(), {}
            return
        receipt = {}
        capture = self.recorder.Capture(self.recorders["compiled_in"], directory, self.args.git_sha,
                                        toro_session=self.spec["toro_session"], capacity=65536)
        with capture:
            probe = capture.register()
            capture.start()
            try:
                yield probe, receipt
            finally:
                probe.stop()
            rows, fixture = collect(directory, capture.finish(), self.oracle)
        require(validate_capture(rows, fixture, self.validator, self.oracle) == 2 * scope_count,
                "enabled capture did not account for each scheduled scope")
        receipt.update(fixture["emitters"][str(os.getpid())]["producers"])

    def sample(self):
        return sample(self.protocol, self.lease)

    def check_delay(self):
        def capture(name, capacity):
            directory = self.scratch / name
            directory.mkdir(mode=0o700)
            return directory, self.recorder.Capture(
                self.recorders["compiled_in"], directory, self.args.git_sha,
                toro_session=self.spec["toro_session"], capacity=capacity)

        before = self.sample()
        control = delay_control(capture, self.validator, self.oracle)
        self.emit("delay_control", {"arm_start": before, "arm_end": self.sample(), **control})

    def calibrate(self, directory, ns):
        def work():
            return True

        def loop(probe):
            for _ in range(self.spec["calibration_scopes"]):
                accepted_scope(probe, work)

        output = {}
        for mode in ("empty", "enabled"):
            manager = (self.probe(directory, mode, scope_count=self.spec["calibration_scopes"])
                       if mode == "enabled" else nullcontext((EmptyProbe(), {})))
            with manager as (probe, accounting):
                with deadline(ns):
                    start, stop, _ = measure_outer(lambda: loop(probe))
                clocked = BoundaryClock(EmptyProbe())
                if mode == "empty":
                    with deadline(ns):
                        loop(clocked)
                require(0 < stop - start <= ns, "calibration missed frozen deadline")
                output[mode] = {"elapsed_ns": stop - start, "boundary_empty_ns": clocked.ns,
                                "accounting": accounting}
        return output

    def slot(self, profile, profile_spec, directory, label, side, mode):
        attempts = profile_spec["attempts"]
        ns = profile_spec["slot_deadline_ns"]
        directory.mkdir(mode=0o700)
        result = {"label": label, "side": side, "mode": mode, "scheduled": attempts,
                  "deadline_ns": ns, "attempts": [], "status": "INVALID"}
        try:
            with profile.slot(directory) as observer, self.probe(
                    directory / "primary", mode, scope_count=len(attempts)) as (probe, accounting):
                result["arm_start"] = self.sample()
                with deadline(ns):
                    result["outer_ns"] = trial(probe, observer, attempts, result["attempts"])
                result["arm_end"] = self.sample()
            result["producer_accounting"] = accounting
            result["verified_receipts"] = sum(row["status"] == "VERIFIED" for row in result["attempts"])
            require(0 < result["outer_ns"] <= ns and result["verified_receipts"] == len(attempts),
                    "missed slot or unverified scheduled work")
            rates = self.rates(result["arm_start"], result["arm_end"], result["outer_ns"])
            result["rates"] = [[group, key, value] for (group, key), value in rates.items()]
            if mode == "enabled":
                result["calibration_start"] = self.sample()
                calibration = self.calibrate(directory / "calibration", ns)
                result["calibration"] = calibration
                result["attribution_attempts"] = []
                with profile.slot(directory) as observer, self.probe(
                        directory / "attribution", mode, scope_count=len(attempts)) as (probe, attributed):
                    clocked = BoundaryClock(probe)
                    result["attribution_start"] = self.sample()
                    with deadline(ns):
                        elapsed = trial(clocked, observer, attempts, result["attribution_attempts"])
                    result["attribution_end"] = self.sample()
                require(0 < elapsed <= ns and result["attribution_attempts"] == result["attempts"],
                        "attribution replay differed or missed deadline")
                self.rates(result["attribution_start"], result["attribution_end"], elapsed)
                result["attribution_accounting"] = attributed
                result["complete_scopes"] = sum(item["complete_scopes"] for item in accounting.values())
                result["calibration_scopes"] = sum(item["complete_scopes"] for item in
                                                   calibration["enabled"]["accounting"].values())
                require(result["calibration_scopes"] == self.spec["calibration_scopes"],
                        "calibration scopes did not reconcile")
                result["scope_incremental_ns"] = calibration["enabled"]["elapsed_ns"] - calibration["empty"]["elapsed_ns"]
                result["attribution_outer_ns"] = elapsed
                result["instrument_attributable_ns"] = (
                    clocked.ns - calibration["empty"]["boundary_empty_ns"] *
                    result["complete_scopes"] / result["calibration_scopes"])
                require(clocked.ns <= elapsed, "boundary attribution overlaps or exceeds outer interval")
            result["drain"] = self.sample()
            result["status"] = "VALID"
        except Exception as error:
            result["reason"] = f"{type(error).__name__}: {error}"
        self.emit("slot", result)
        return result

    def rates(self, start, end, elapsed_ns):
        require(all(start["factory"][name]["threads"] == end["factory"][name]["threads"]
                    for name in self.lease["factory"]), "factory thread identities changed within a slot")
        return self.oracle.covariate_rates(
            {"arm_start": start, "arm_end": end}, self.protocol["controls"],
            self.lease["factory"], elapsed_ns / 1_000_000_000)

    def group(self, profile, spec, directory, prefix, order, *, dormant=False):
        # Emit each half even when its mate fails. Rejected groups stay in the
        # journal and never enter the bootstrap.
        rows = []
        for index, side in enumerate(order):
            mode = "compiled_in" if side == "A" else "compiled_out" if dormant else "enabled"
            label = f"{prefix}-{index}-{side}"
            row = self.slot(profile, spec, directory / label, label, side, mode)
            rows.append(row)
            if row["status"] != "VALID":
                # Lost lease or invalid acquisition cannot authorize a second half.
                for skipped, pending in enumerate(order[index + 1:], start=index + 1):
                    self.emit("slot", {"label": f"{prefix}-{skipped}-{pending}", "side": pending,
                                       "status": "NOT-RUN", "scheduled": spec["attempts"]})
                break
        try:
            require(len(rows) == len(order) and all(row["status"] == "VALID" for row in rows), "invalid slot")
            for first, second in zip(rows[::2], rows[1::2]):
                rates = [{(g, k): v for g, k, v in row["rates"]} for row in (first, second)]
                self.oracle.assert_matched(*rates, self.protocol["controls"]["pair_tolerance_pct"])
                require(first["attempts"] == second["attempts"], "verified outcomes differ")
            require(min(order.count(side) for side in "AB") >= (1 if len(order) == 2 else
                    self.protocol["estimator"]["minimum_scheduled_work_per_non_latency_arm_per_block"]
                    ["P"]["registered_workloads"]), "block workload floor")
        except ValueError as error:
            self.emit("rejected_group", {"group": prefix, "reason": str(error), "replacement": None})
            raise
        return rows

    def profile(self, name, directory, pilots, orders):
        spec = self.spec["profiles"][name]
        directory.mkdir(mode=0o700)
        # The scheduler grant is checked again immediately before acquiring the live profile.
        before = calm_window.sample(self.protocol, self.lease, calm_window.inspect(), monotonic_ns(),
                                    acquisition=name == "live")
        boot_ns = time.clock_gettime_ns(time.CLOCK_BOOTTIME)
        try:
            with command_workload.open_profile(spec, directory, pinned) as adapter:
                assert_private_display(adapter, name, spec["display"], boot_ns)
                for index, order in enumerate(pilots):
                    self.group(adapter, spec, directory, f"pilot-{index}", order)
                primary = []
                dormant = []
                for index, order in enumerate(orders):
                    primary.append(self.group(adapter, spec, directory, f"primary-{index}", order))
                    dormant.append(self.group(adapter, spec, directory, f"dormant-{index}", order, dormant=True))
        finally:
            after = self.sample()
            self.emit("profile_drained", {"profile": name, "boundary": after})
            require(after["threads"] == before["threads"], "profile left owned tasks or changed scope roster")
        return {"budgets": score(primary, self.protocol),
                "dormant_comparison": score(dormant, self.protocol, dormant=True)}


def run(args, scratch, protocol, arm, spec, admission_receipt, journal):
    def emit(kind, data):
        journal.write(json.dumps({"kind": kind, **data}, sort_keys=True, allow_nan=False) + "\n")
        journal.flush()

    emit("admission", admission_receipt)
    try:
        runner = Run(args, scratch, protocol, spec, emit)
        pilots, orders = schedule(protocol["estimator"])
        for profile in spec["profiles"].values():
            for item in profile["inputs"].values():
                pinned(item["path"], item["sha256"])
            for kind in ("backend", *(() if profile["display"] is None else ("x_server",))):
                binary = profile[kind]
                pinned(binary["path"], binary["sha256"], maximum=256 << 20)
        code = [Path(__file__), Path(calm_window.__file__), Path(command_workload.__file__),
                Path(__file__).with_name("qualify.py")]
        emit("freeze", {"registration_sha256": args.registration_sha256, "registration": spec,
                        "base_git_sha": args.git_sha, "protocol_pins": PINS, "builds": runner.builds,
                        "harness_sha256": {path.name: sha256(path.read_bytes()).hexdigest() for path in code},
                        "pilot_orders": pilots, "qualification_orders": orders,
                        "estimator": protocol["estimator"], "endpoint": arm["endpoint"],
                        "budgets": protocol["budgets"], "controls": protocol["controls"]})
        runner.check_delay()
        profiles = {}
        for name in arm["profiles"]:
            profiles[name] = runner.profile(name, scratch / name.replace(" ", "-"), pilots, orders)
            emit("profile", {"profile": name, **profiles[name]})
        passed = all(data["pass"] for profile in profiles.values() for data in profile["budgets"].values())
        result = {"status": "PASS" if passed else "BUDGET-FAIL", "profiles": profiles}
    except Exception as error:
        result = {"status": "INVALID", "reason": f"{type(error).__name__}: {error}"}
    emit("terminal", result)
    return result
