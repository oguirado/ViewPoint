"""Register and verify independently witnessed ViewPoint baseline acquisitions.

The caller authenticates and pins the input seals before handing them to this
module. A seal provides byte integrity. Authority comes from the owner and
independent producers that supplied the pins. Verification grants no dispatch.
"""

import argparse
from collections import defaultdict
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import re
import select
from statistics import median
import time

from engine.custody.archive import Archive
from engine.safety.witness import RAM_FLOOR_BYTES, SCHEMA as WITNESS_SCHEMA, Witness
from engine.trials.pairs import Seal, Source, publish, read

GUARDS = "viewpoint.venue.guards.v1"
INCUMBENT = "viewpoint.venue.incumbent.v1"
REGISTRATION = "viewpoint.venue.registration.v1"
CAPTURE = "viewpoint.venue.capture.v1"
OBSERVATIONS = "viewpoint.venue.observations.v1"
JOURNAL = "viewpoint.venue.witness.v1"
RECEIPT = "viewpoint.venue.receipt.v1"
SOURCE_ROW = "viewpoint.venue.source.v1"
_CLOCK_KIND = "CLOCK_MONOTONIC"

_INPUTS = {
    "registration": REGISTRATION, "guards": GUARDS, "incumbent": INCUMBENT,
    "capture": CAPTURE, "observations": OBSERVATIONS, "journal": JOURNAL,
}
_LOADED_CPUS = {"A725": [*range(5), *range(10, 15)], "X925": [*range(5, 10), 15]}
_ISOLATED_CPUS = list(range(16, 20))
_STRATUM = ("workload", "fixture", "load", "backend", "epoch", "core_class")
_MATCH = ("frames", "calls", "seed", "warmup_sha256", "initial_sha256", "load_sha256",
          "placement_sha256")
_EXCLUSIONS = {"foreign_activity", "ledger_overlap", "acquisition_interrupted"}
_STATE = ("initial_sha256", "mount_sha256", "cache_sha256", "queue_sha256", "workers_sha256")
_HELPERS = ("launcher", "observer", "reducer", "ledger")
_RESOURCE_IDS = ("mutable_root_id", "cache_id", "queue_id", "worker_pool_id")
_COUNTERS = ("competing_cpu_ns", "cpu_psi_us", "io_bytes", "reclaim_pages", "reap_ns",
             "timer_overlaps", "thermal_millic", "frequency_khz")
_GATES = {
    "authority": ("authenticated, separately pinned producers", "reacquire producer pins"),
    "binding": ("the registered run, route and guard set", "obtain evidence bound to the registration"),
    "ownership": ("fresh owner and matching process birth, boot and cgroup", "reacquire owner/process proof"),
    "lease": ("current run-bound resource lease", "obtain a fresh lease and repeat the block"),
    "deadline": ("every boundary in the granted quiet window", "stop collection at the quiet deadline"),
    "affinity": ("registered measured and helper placement", "reacquire with verified effective masks"),
    "clock": ("same monotonic clock and continuous checks", "reacquire clock and polling proof"),
    "independence": ("fresh reset and independent clean reference", "isolate state and repeat the comparison"),
    "exclusion": ("predeclared rule with an independently witnessed event", "retain the raw attempt and reconcile exclusion"),
    "schedule": ("registered blocks and complete matched calls", "reconcile all assignments and attempts"),
    "witness": ("durable independent Witness start and drain", "reconcile the Witness journal before replay"),
    "incumbent": ("independently captured incumbent for the route and scope", "obtain the MAIN/Tools incumbent control"),
}
_SHA = re.compile(r"[a-f0-9]{64}\Z")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}\Z")


class VenueError(ValueError):
    """A named failed predicate and the operand that discriminates it."""

    def __init__(self, predicate, at, observed):
        super().__init__(f"{predicate} at {at}: {observed}")
        family = predicate.split(".")[1]
        expected, action = _GATES[family]
        self.diagnosis = {
            "predicate": predicate, "at": at, "expected": expected, "observed": observed,
            "broken_assumption": family, "failure_class": family, "action": action,
        }


def _need(condition, predicate, at, observed):
    if not condition:
        raise VenueError(predicate, at, observed)


def _sha(value):
    return isinstance(value, str) and _SHA.fullmatch(value) is not None


def _id(value):
    return isinstance(value, str) and _ID.fullmatch(value) is not None


def _uint(value):
    return type(value) is int and value >= 0


def _seal(schema, body):
    return Seal(json.dumps({**body, "schema": schema}, sort_keys=True, separators=(",", ":"),
                           allow_nan=False).encode("ascii"))


def seal_witness(witness, *, clock_provenance=None):
    """Snapshot the durable journal with the producer's clock provenance."""
    if not isinstance(witness, Witness):
        raise TypeError("a durable Witness is required")
    body = {"rows": witness.journal()}
    if clock_provenance is not None:
        body["clock_provenance"] = clock_provenance
    return _seal(JOURNAL, body)


def _index(rows, key, predicate):
    indexed = {}
    for row in rows:
        value = row[key]
        _need(_id(value) and value not in indexed, predicate, key, value)
        indexed[value] = row
    return indexed


def _stratum(block):
    return tuple(block[key] for key in _STRATUM)


def _check_block(block):
    at = block["block_id"]
    work = block["work"]
    _need(len(at) <= 90 and all(_id(block[key]) for key in (*_STRATUM, "session_id", "lease_id"))
          and block["workload"] in {"mesh", "marks-only"}
          and block["core_class"] in _LOADED_CPUS and block["venue"] in {"loaded", "quiet"}
          and block["design"] in {"crossover", "fresh"}
          and block["kind"] in {"aa", "holdout"}, "venue.schedule.block", at, block)
    _need(set(work) == set(_MATCH) and _uint(work["seed"])
          and all(_sha(work[key]) for key in _MATCH if key.endswith("_sha256"))
          and all(isinstance(work[key], list) and work[key] and all(map(_id, work[key]))
                  and len(set(work[key])) == len(work[key]) for key in ("frames", "calls")),
          "venue.schedule.matched_work", at, work)


def _attempt_id(run_id, slot_id):
    return sha256(json.dumps([run_id, slot_id], separators=(",", ":")).encode()).hexdigest()


def _make_schedule(plan, blocks):
    groups = defaultdict(list)
    indexed = _index(blocks, "block_id", "venue.schedule.block_id")
    rng = random.Random(plan["seed"])
    sessions = {}
    for block_id, block in sorted(indexed.items()):
        _check_block(block)
        cell = _stratum(block), block["venue"], block["design"]
        session = block["session_id"]
        _need(sessions.setdefault(session, (cell, block["lease_id"])) == (cell, block["lease_id"]),
              "venue.schedule.session", block_id, session)
        groups[cell, block["kind"]].append(block_id)
    _need(groups, "venue.schedule.empty", "registration", [])
    if plan["phase"] == "calibration":
        _need(all(kind == "aa" for _, kind in groups), "venue.schedule.blind_calibration",
              "registration", sorted(groups))
        matched = defaultdict(set)
        for block in indexed.values():
            matched[_stratum(block), _work_key(block)].add((block["venue"], block["design"]))
        required = {(venue, design) for venue in ("loaded", "quiet") for design in ("crossover", "fresh")}
        _need(all(cells == required for cells in matched.values()),
              "venue.schedule.crossed_pilot", "registration", sorted(matched))
    else:
        _need(any(kind == "holdout" for _, kind in groups), "venue.schedule.holdout_missing",
              "registration", sorted(groups))
    for cell, kind in groups:
        if kind == "holdout":
            reference = [
                indexed[key] for key in groups.get((cell, "aa"), ())
            ]
            for key in groups[cell, kind]:
                block = indexed[key]
                _need(any(row["work"] == block["work"] and row["session_id"] == block["session_id"]
                          for row in reference), "venue.independence.matched_aa", key, cell)

    _need(len(indexed) <= plan["max_blocks"], "venue.schedule.budget", "registration", len(indexed))
    schedule = []
    for key, block_ids in sorted(groups.items()):
        cells_by_work = defaultdict(list)
        for block_id in block_ids:
            block = indexed[block_id]
            matching = _work_key(block)
            cells_by_work[block["session_id"], matching].append(block_id)
        for work_group, ids in sorted(cells_by_work.items()):
            _need(len(ids) % 4 == 0, "venue.schedule.unbalanced_blocks", work_group[0], ids)
            allocation = [(order, side) for order in ("ABBA", "BAAB")
                          for side in ("left", "right")] * (len(ids) // 4)
            rng.shuffle(allocation)
            for block_id, (order, first_side) in zip(ids, allocation):
                block = indexed[block_id]
                second_side = "right" if first_side == "left" else "left"
                legs, seen_sides = [], set()
                for index, label in enumerate(order):
                    # Assign a physical side per period, independent of label.
                    side = first_side if index in (0, 2) else second_side
                    if block["design"] == "fresh":
                        side = first_side if label == order[0] else second_side
                    slot_id = f"{block_id}.{index + 1}"
                    sentinel_id = f"{slot_id}.s"
                    legs.append({
                        "slot_id": slot_id, "sentinel_id": sentinel_id,
                        "attempt_id": _attempt_id(plan["run_id"], slot_id),
                        "sentinel_attempt_id": _attempt_id(plan["run_id"], sentinel_id),
                        "period": index + 1, "label": label, "side": side,
                        "predecessor": order[index - 1] if index else None,
                        "first_on_side": side not in seen_sides,
                        "exposure": label if block["kind"] == "holdout" else "A",
                    })
                    seen_sides.add(side)
                schedule.append({**block, "order": order, "legs": legs})
    return sorted(schedule, key=lambda row: row["block_id"])


def register(plan, blocks, *, guards, incumbent):
    """Freeze balanced seeded orders, matched work, exclusions and clock limits."""
    _need(plan["phase"] in {"calibration", "confirmation"}
          and plan["origin"] in {"fixture", "live"}
          and all(_id(plan[key]) for key in ("run_id", "owner", "clock"))
          and (plan.get("clock_kind") == _CLOCK_KIND
               or (plan["origin"] == "fixture" and "clock_kind" not in plan))
          and all(_sha(plan[key]) for key in ("route_sha256", "protocol_sha256"))
          and all(_uint(plan[key]) and plan[key] > 0 for key in
                  ("max_poll_gap_ns", "max_sentinel_lag_ns", "max_clock_tick_ns"))
          and _uint(plan["seed"]) and _uint(plan["max_blocks"]) and plan["max_blocks"] > 0
          and isinstance(plan["exclusions"], list)
          and set(plan["exclusions"]) <= _EXCLUSIONS
          and plan["helper_affinity"].keys() == set(_HELPERS)
          and all(_cpu_mask(mask) for mask in plan["helper_affinity"].values()),
          "venue.schedule.plan", "registration", plan)
    _need(isinstance(guards, Seal) and isinstance(incumbent, Seal), "venue.authority.pins",
          "registration", "guard and incumbent seals required")
    return _seal(REGISTRATION, {
        "plan": plan, "guards_sha256": guards.digest, "incumbent_sha256": incumbent.digest,
        "blocks": _make_schedule(plan, blocks),
    })


def _identity(record):
    return record["pid"], record["start_ticks"], record["cgroup_inode"], record["invocation"]


def _process(record, expected, at):
    actual = _identity(record)
    if actual[0] == expected[0]:
        _need(actual[1] == expected[1], "venue.ownership.recycled_pid", at, [expected[1], actual[1]])
    _need(actual == expected and all(_uint(n) and n > 0 for n in actual[:3]) and _id(actual[3]),
          "venue.ownership.process", at, list(actual))


def source_row(kind, subject, assertion):
    """Build the archive row committing to a venue assertion before citation."""
    body = {key: value for key, value in assertion.items() if key != "source"}
    commit = _seal(SOURCE_ROW, {"kind": kind, "subject": subject, "body": body})
    return {"schema": SOURCE_ROW, "assertion_sha256": commit.digest}


def _source(assertion, cuts, producer, at, kind):
    record = assertion["source"]
    try:
        source = Source(**record)
    except (TypeError, ValueError) as exc:
        raise VenueError("venue.authority.coordinate", at, record) from exc
    owner, coordinates = cuts.setdefault(source.cut_id, (producer, {}))
    _need(owner == producer, "venue.authority.shared_cut", at, record)
    key = source.digest, source.line
    _need(key not in coordinates, "venue.authority.reused_coordinate", at, record)
    coordinates[key] = (at, source_row(kind, at, assertion))


def _verify_source_cuts(archive, cuts):
    for cut_id, (producer, expected) in cuts.items():
        try:
            cut = archive.read_cut(cut_id)
        except (OSError, ValueError) as exc:
            raise VenueError("venue.authority.source_cut", cut_id, str(exc)) from exc
        manifest = cut["manifest"]
        _need(manifest["status"] == "CLOSED" and manifest["producer"] == producer
              and manifest["native_schema"] == SOURCE_ROW,
              "venue.authority.source_cut", cut_id, producer)
        actual = {(entry["coordinate"]["digest"], entry["coordinate"]["line"]): entry["row"]
                  for entry in cut["rows"]}
        for key, (at, row) in expected.items():
            _need(actual.get(key) == row, "venue.authority.source_row", at, [cut_id, *key])


def _boot_clock(proof, binding, at):
    _need(proof["boot"] == binding["boot"], "venue.ownership.boot", at, proof["boot"])
    _need(proof["clock"] == binding["plan"]["clock"]
          and proof.get("clock_kind") == binding["plan"].get("clock_kind")
          and proof["time_ns_inode"] == binding["time_ns_inode"]
          and proof["clock_tick_ns"] == binding["clock_tick_ns"],
          "venue.clock.domain", at, [proof.get("clock"), proof.get("clock_kind")])


def _lease(proof, lease, block, binding, at):
    _need(proof["lease_id"] == block["lease_id"] and lease["lease_id"] == block["lease_id"]
          and lease["run_id"] == binding["plan"]["run_id"] and lease["owner"] == binding["plan"]["owner"]
          and lease["boot"] == binding["boot"] and lease["clock"] == binding["plan"]["clock"]
          and lease.get("clock_kind") == binding["plan"].get("clock_kind")
          and lease["owner_identity"] == binding["owner_identity"]
          and lease["venue"] == block["venue"] and lease["core_class"] == block["core_class"]
          and _uint(lease["issued_ns"]) and _uint(lease["expires_ns"])
          and lease["issued_ns"] <= proof["ns"] < lease["expires_ns"],
          "venue.lease.stale_or_foreign", at, [proof["lease_id"], proof["ns"], lease])
    if block["venue"] == "quiet":
        _need(_uint(lease["quiet_start_ns"]) and _uint(lease["quiet_deadline_ns"])
              and lease["quiet_start_ns"] <= proof["ns"] < lease["quiet_deadline_ns"],
              "venue.deadline.quiet", at, [proof["ns"], lease["quiet_deadline_ns"]])


def _cpu_mask(mask):
    return (isinstance(mask, list) and bool(mask) and all(map(_uint, mask))
            and mask == sorted(set(mask)))


def _placement(proof, block, plan, at):
    cpus = _ISOLATED_CPUS if block["venue"] == "quiet" else _LOADED_CPUS[block["core_class"]]
    _need(proof["affinity"] == cpus and proof["effective_cpus"] == cpus,
          "venue.affinity.measured", at, [cpus, proof["affinity"], proof["effective_cpus"]])
    helpers = proof["helpers"]
    _need(helpers == plan["helper_affinity"] and (
        block["venue"] != "quiet" or all(set(mask).isdisjoint(cpus) for mask in helpers.values())
    ), "venue.affinity.helpers", at, [plan["helper_affinity"], helpers])


def _check_checkpoint(block, proof, lease, binding, plan, at):
    bound = {**binding, "plan": plan}
    _boot_clock(proof, bound, at)
    _need(_uint(proof["ns"]), "venue.clock.tick", at, proof["ns"])
    _lease(proof, lease, block, bound, at)
    _process(proof["owner_process"], tuple(bound["owner_identity"]), at)
    _placement(proof, block, plan, at)
    _need(proof["parada"] is False, "venue.witness.stop", at, proof["ns"])


def check_checkpoint(block, proof, lease, binding, plan, *, at="checkpoint"):
    """Check a live observer snapshot before opening work and at each poll."""
    _check_checkpoint(block, proof, lease, binding, plan, at)
    _need(block["venue"] != "quiet" or proof["quiet_verified"] is True,
          "venue.deadline.quiet_activity", at, proof.get("quiet_verified"))


def _check_leg(spec, block, capture, proof, lease, bound, sources):
    at = capture["slot_id"]
    sentinel = at == spec["sentinel_id"]
    expected_exposure = "A" if sentinel else spec["exposure"]
    _need(capture["work"] == block["work"] and proof["work"] == block["work"]
          and all(capture[key] == proof[key] == spec[key] for key in ("side", "period", "predecessor")),
          "venue.schedule.matched_work", at, capture["work"])
    _need(capture["exposure"] == proof["exposure"] == expected_exposure,
          "venue.independence.exposure", at, [capture["exposure"], proof["exposure"]])
    history = proof["history"]
    _source(history, sources, bound["observer"], at, "history")
    _need(history["complete"] is True and type(history["b_since_reset"]) is bool
          and type(history["b_ever"]) is bool and type(history["contamination_declared"]) is bool,
          "venue.independence.history_missing", at, history)
    _need(history["contamination_declared"] is False, "venue.independence.declared_contamination",
          at, history)
    requires_never_b = sentinel or (block["design"] == "fresh" and expected_exposure == "A")
    _need(history["b_since_reset"] == (expected_exposure == "B")
          and (expected_exposure != "B" or history["b_ever"])
          and (not requires_never_b or not history["b_ever"]),
          "venue.independence.undeclared_contamination", at, history)
    snapshots = proof["snapshots"]
    _need(isinstance(snapshots, list) and len(snapshots) >= 2,
          "venue.clock.polls_missing", at, snapshots)
    before, after = snapshots[0], snapshots[-1]
    resets = before["reset_id"], after["reset_id"]
    new_start = sentinel or block["design"] == "crossover" or spec["first_on_side"]
    _need(_id(resets[0]) and resets[0] == resets[1] and before["reset_verified"] is new_start
          and before["drained"] is True and after["drained"] is True
          and (not new_start or before["state"]["initial_sha256"] == block["work"]["initial_sha256"]),
          "venue.independence.reset", at, [resets, before["state"]])
    times, quiet = [], []
    for snapshot in snapshots:
        _source(snapshot, sources, bound["observer"], at, "snapshot")
        _check_checkpoint(block, snapshot, lease, bound, bound["plan"], at)
        _process(snapshot["process"], _identity(before["process"]), at)
        if block["venue"] == "quiet":
            _need(type(snapshot["quiet_verified"]) is bool, "venue.deadline.quiet_observation",
                  at, snapshot["quiet_verified"])
            quiet.append(snapshot["quiet_verified"])
        _need(snapshot["reset_id"] == resets[0] and all(
            _id(snapshot[key]) and snapshot[key] == before[key] for key in _RESOURCE_IDS
        ) and set(snapshot["state"]) == set(_STATE) and all(map(_sha, snapshot["state"].values())),
              "venue.independence.state", at, snapshot["state"])
        counters = snapshot["counters"]
        _need(set(counters) == set(_COUNTERS)
              and all(value is None or _uint(value) for value in counters.values()),
              "venue.schedule.venue_counters", at, counters)
        times.append(snapshot["ns"])
    _need(all(0 < b - a <= bound["plan"]["max_poll_gap_ns"] for a, b in zip(times, times[1:])),
          "venue.clock.poll_gap", at, times)
    calls = capture["calls"]
    _need([row["call_id"] for row in calls] == block["work"]["calls"],
          "venue.schedule.calls", at, [row["call_id"] for row in calls])
    latencies = []
    for row in calls:
        _source(row, sources, bound["capture"], at, "call")
        if "clock_kind" in bound["plan"] or "clock_kind" in row:
            _boot_clock(row, bound, at)
        start, end = row["start_ns"], row["end_ns"]
        _need(_uint(start) and _uint(end) and times[0] <= start < end <= times[-1]
              and row["clock"] == bound["plan"]["clock"],
              "venue.clock.call", at, [start, end, row["clock"]])
        latencies.append(end - start)
    ordered = sorted(latencies)
    p95 = ordered[(95 * len(ordered) + 99) // 100 - 1]
    return {
        "slot_id": at, "side": spec["side"], "period": spec["period"], "label": spec["label"],
        "predecessor": spec["predecessor"], "exposure": expected_exposure, "reset_id": resets[0],
        "window_ns": [times[0], times[-1]], "latencies_ns": latencies, "empirical_p95_ns": p95,
        "p95_ties": ordered.count(p95), "distinct_latency_ticks": len(set(ordered)),
        "quiet_observed": all(quiet) if quiet else None,
        "clock_tick_ns": bound["clock_tick_ns"], "history": history["source"],
        "start_source": before["source"], "end_source": after["source"],
        "state_start": before["state"], "state_end": after["state"],
        "resources": [before[key] for key in _RESOURCE_IDS], "process": before["process"],
        "counters_start": before["counters"], "counters_end": after["counters"],
    }


def _parse_cpus(value):
    cpus = set()
    for span in value.split(","):
        first, _, last = span.partition("-")
        start = int(first)
        stop = int(last) if last else start
        if start < 0 or stop < start:
            raise ValueError("invalid Linux CPU mask")
        cpus.update(range(start, stop + 1))
    if not cpus:
        raise ValueError("empty Linux CPU mask")
    return sorted(cpus)


def observe_linux_process(pid, *, invocation, clock):
    """Read the current process birth, boot, CPU placement and monotonic clock.

    Supply the invocation from the authenticated manager receipt. This observes
    kernel state only. The independent collector supplies leases, reset proofs,
    helper observations, quiet checks and source coordinates.
    """
    _need(_uint(pid) and pid > 0 and _id(invocation) and _id(clock),
          "venue.ownership.process", "linux", pid)
    directory = Path("/proc") / str(pid)
    cgroup_root = Path("/sys/fs/cgroup")
    boot_file = Path("/proc/sys/kernel/random/boot_id")
    clock_kind = time.CLOCK_MONOTONIC

    def read_identity():
        stat = (directory / "stat").read_text()
        # comm is parenthesized and may contain spaces or closing parentheses.
        start_ticks = int(stat.rpartition(") ")[2].split()[19])
        names = [line[3:] for line in (directory / "cgroup").read_text().splitlines()
                 if line.startswith("0::")]
        if len(names) != 1 or not names[0].startswith("/"):
            raise ValueError("one cgroup v2 path is required")
        path = (cgroup_root / names[0].lstrip("/")).resolve(strict=True)
        if not path.is_relative_to(cgroup_root):
            raise ValueError("cgroup path escapes the kernel mount")
        return (start_ticks, path, path.stat().st_ino, (directory / "ns/time").stat().st_ino)

    try:
        fd = os.pidfd_open(pid)
        try:
            poll = select.poll()
            poll.register(fd, select.POLLIN)
            boot = boot_file.read_text().strip()
            birth = read_identity()
            start_ticks, path, cgroup_inode, time_inode = birth
            if time_inode != Path("/proc/self/ns/time").stat().st_ino:
                raise ValueError("process and observer clock namespaces differ")
            affinity = sorted(os.sched_getaffinity(pid))
            effective = _parse_cpus((path / "cpuset.cpus.effective").read_text().strip())
            coordinates = {
                "boot": boot, "clock": clock, "clock_kind": _CLOCK_KIND, "time_ns_inode": time_inode,
                "ns": time.clock_gettime_ns(clock_kind),
                "clock_tick_ns": round(time.clock_getres(clock_kind) * 1_000_000_000),
                "process": {"pid": pid, "start_ticks": start_ticks,
                            "cgroup_inode": cgroup_inode, "invocation": invocation},
                "affinity": affinity, "effective_cpus": effective,
            }
            if (poll.poll(0) or birth != read_identity() or affinity != sorted(os.sched_getaffinity(pid))
                    or effective != _parse_cpus((path / "cpuset.cpus.effective").read_text().strip())
                    or boot != boot_file.read_text().strip()):
                raise ValueError("process identity or placement changed during observation")
            return coordinates
        finally:
            os.close(fd)
    except (OSError, ValueError, IndexError) as exc:
        raise VenueError("venue.ownership.kernel_observation", pid, str(exc)) from exc


def witness_process_identity(boot, process):
    """Bind a Witness reservation to a boot-specific process rather than its PID alone."""
    return sha256(json.dumps([boot, *_identity(process)], separators=(",", ":")).encode()).hexdigest()


def _journal(rows, bound):
    _need(rows and rows[0]["kind"] == "binding" and rows[0]["schema"] == WITNESS_SCHEMA
          and rows[0]["owner"] == bound["plan"]["owner"] and rows[0]["observer"] == bound["observer"],
          "venue.witness.binding", "journal", "missing or mismatched Witness binding")
    by_attempt = defaultdict(list)
    previous = 0
    for seq, row in enumerate(rows, 1):
        _need(row["seq"] == seq and row["clock_domain"] == bound["plan"]["clock"]
              and _uint(row["observed_ns"]) and _uint(row["recorded_ns"])
              and row["observed_ns"] <= row["recorded_ns"] and previous <= row["recorded_ns"],
              "venue.witness.order", seq, row)
        previous = row["recorded_ns"]
        _need(row["kind"] not in {"stop", "stop_observed", "clock_epoch_changed"},
              "venue.witness.stop", seq, row)
        if row["attempt_id"] is not None:
            by_attempt[row["attempt_id"]].append(row)
    return by_attempt


def _join_witness(rows, result, bound, block, lease):
    at = result["slot_id"]
    _need([row["kind"] for row in rows] ==
          ["reserved", "dispatch_intent", "attempt_started", "drained", "terminal"],
          "venue.witness.lifecycle", at, [row["kind"] for row in rows])
    reserved, intent, start, drain, terminal = rows
    process = result["process"]
    expected = witness_process_identity(bound["boot"], process)
    entered, exited = result["window_ns"]
    _need(reserved["process_identity"] == drain["process_identity"] == expected
          and reserved["generation"] == drain["generation"] == process["start_ticks"]
          and drain["observer"] == bound["observer"]
          and all(drain[flag] is True for flag in ("process_retired", "leases_released", "resources_settled")),
          "venue.witness.process", at, [reserved, drain])
    _need(_uint(reserved["available_bytes"]) and reserved["available_bytes"] >= RAM_FLOOR_BYTES
          and terminal["generation"] == process["start_ticks"]
          and terminal["drain_ns"] == drain["observed_ns"]
          and terminal["drain_clock_domain"] == bound["plan"]["clock"]
          and terminal["released_bytes"] == reserved["reserved_bytes"],
          "venue.witness.terminal", at, terminal)
    for boundary in (reserved, intent, start, drain):
        _lease({"lease_id": lease["lease_id"], "ns": boundary["observed_ns"]}, lease, block, bound, at)
    # Observation surrounds the timed calls. The independent durable drain
    # must cover the complete observation and precede terminal publication.
    _need(reserved["observed_ns"] <= intent["observed_ns"] <= start["observed_ns"]
          <= entered <= exited <= drain["observed_ns"] <= terminal["observed_ns"],
          "venue.witness.window", at, [entered, exited, start["observed_ns"], drain["observed_ns"]])


def _check_exclusion(block, capture, proof, binding, lease, sources, missing):
    at = block["block_id"]
    claim, event = capture["exclusion"], proof["exclusion_event"]
    if claim is None and event is None and not missing:
        return None
    _need(isinstance(claim, dict) and isinstance(event, dict)
          and claim.keys() == {"rule", "source"} and claim == {"rule": event["rule"], "source": event["source"]}
          and claim["rule"] in binding["plan"]["exclusions"]
          and event["block_id"] == at and event["observer"] == binding["observer"]
          and ((event["rule"] == "acquisition_interrupted") == bool(missing))
          and event.get("first_missing_slot") == (missing[0] if missing else None),
          "venue.exclusion.forged", at, {"claimed": claim, "observed": event})
    _source(event, sources, binding["observer"], at, "exclusion")
    _need(_uint(event["ns"]), "venue.exclusion.tick", at, event)
    slots = proof["slots"]
    if slots:
        lo = min(row["snapshots"][0]["ns"] for row in slots)
        hi = max(row["snapshots"][-1]["ns"] for row in slots)
        timely = (hi <= event["ns"] <= hi + binding["plan"]["max_poll_gap_ns"]
                  if missing else lo <= event["ns"] <= hi)
        _need(timely, "venue.exclusion.outside_block", at, event)
    _boot_clock(event, binding, at)
    _lease(event, lease, block, binding, at)
    return event


def _check_block_rows(block, capture, proof, lease, bound, attempts, sources):
    block_id = block["block_id"]
    captures = _index(capture["slots"], "slot_id", "venue.schedule.slot")
    observations = _index(proof["slots"], "slot_id", "venue.schedule.slot")
    ordered_slots = [leg[key] for leg in block["legs"] for key in ("slot_id", "sentinel_id")]
    covered = set(ordered_slots[:len(captures)])
    missing = ordered_slots[len(captures):]
    _need(captures.keys() == observations.keys() == covered,
          "venue.schedule.coverage", block_id, {"planned": ordered_slots,
              "capture": sorted(captures), "observations": sorted(observations)})
    results, sentinels = [], []
    for leg in block["legs"]:
        for key, attempt_key, series in (
            ("slot_id", "attempt_id", results), ("sentinel_id", "sentinel_attempt_id", sentinels),
        ):
            slot_id = leg[key]
            if slot_id in covered:
                item = _check_leg(leg, block, captures[slot_id], observations[slot_id],
                                  lease, bound, sources)
                attempt_id = leg[attempt_key]
                _join_witness(attempts.pop(attempt_id, ()), item, bound, block, lease)
                item["attempt_id"] = attempt_id
                series.append(item)
    for leg, sentinel in zip(results, sentinels):
        offsets = [abs(a - b) for a, b in zip(leg["window_ns"], sentinel["window_ns"])]
        _need(max(offsets) <= bound["plan"]["max_sentinel_lag_ns"],
              "venue.independence.sentinel_lag", leg["slot_id"], offsets)
    _need(all(a["window_ns"][1] <= b["window_ns"][0] for a, b in zip(results, results[1:])),
          "venue.clock.period_order", block_id, [row["window_ns"] for row in results])
    excluded = _check_exclusion(block, capture, proof, bound, lease, sources, missing)
    quiet_missed = [item["slot_id"] for item in results + sentinels if item["quiet_observed"] is False]
    _need(not quiet_missed or (excluded and excluded["rule"] in {"foreign_activity", "ledger_overlap"}),
          "venue.deadline.quiet_activity", block_id, quiet_missed)
    details = {key: value for key, value in block.items() if key != "legs"}
    return {**details, "legs": results, "sentinels": sentinels, "unobserved_slots": missing,
            "exclusion": excluded}


def _check_isolation(blocks):
    resets = {}
    resources = {}
    windows = defaultdict(list)
    for block in blocks:
        for series in ("legs", "sentinels"):
            for leg in block[series]:
                if series == "sentinels":
                    scope = ("sentinel", block["block_id"], leg["side"])
                    provenance = ("sentinel",)
                else:
                    scope = (block["block_id"], leg["side"]) if block["design"] == "fresh" else (leg["slot_id"],)
                    provenance = ("fresh", *scope) if block["design"] == "fresh" else ("crossover",)
                _need(resets.setdefault(leg["reset_id"], scope) == scope,
                      "venue.independence.reused_reset", leg["slot_id"], leg["reset_id"])
                for field, value in zip(_RESOURCE_IDS, leg["resources"]):
                    _need(resources.setdefault((field, value), provenance) == provenance,
                          "venue.independence.shared_state", leg["slot_id"], [field, value])
                    windows[field, value].append((*leg["window_ns"], leg["slot_id"]))
    for resource, series in windows.items():
        ordered = sorted(series)
        for before, after in zip(ordered, ordered[1:]):
            _need(before[1] <= after[0], "venue.independence.concurrent_state", after[2],
                  [list(resource), before[2]])
    for block in blocks:
        if block["design"] != "fresh" or block["unobserved_slots"]:
            continue
        sides = defaultdict(list)
        for leg in block["legs"]:
            sides[leg["side"]].append(leg)
        for left, right in sides.values():
            _need(
                all(left[key] == right[key] for key in ("label", "exposure", "reset_id", "resources"))
                and left["state_end"] == right["state_start"],
                "venue.independence.fresh_environment", right["slot_id"], left["slot_id"],
            )


def _work_key(row):
    return json.dumps(row["work"], sort_keys=True)


def _cohort_key(row):
    return (*_stratum(row), row["venue"], row["design"], row["session_id"], _work_key(row))


def _ref_key(leg):
    return tuple(leg[key] for key in ("side", "period", "label", "predecessor"))


def _baseline(blocks):
    cohorts = {}
    for row in blocks:
        group = cohorts.setdefault((_cohort_key(row), row["kind"]), [])
        if row["exclusion"] is None:
            group.append(row)
    missing = defaultdict(list)
    for (key, kind), clean in sorted(cohorts.items()):
        combinations = {(row["order"], row["legs"][0]["side"]) for row in clean}
        if len(combinations) < 4:
            missing[key].append(f"venue.independence.{kind}_support")
    for (key, kind), rows in sorted(cohorts.items()):
        if kind != "holdout" or key in missing:
            continue
        clean = cohorts[key, "aa"]
        for row in rows:
            for leg in row["legs"]:
                if leg["exposure"] != "A":
                    continue
                refs = [aa_leg["slot_id"] for aa in clean for aa_leg in aa["legs"]
                        if _ref_key(aa_leg) == _ref_key(leg)]
                _need(refs, "venue.independence.matched_aa", leg["slot_id"], _ref_key(leg))
                leg["aa_references"] = refs
    return missing


def _descriptive(blocks, missing):
    groups = defaultdict(list)
    for block in blocks:
        key = (*_stratum(block), block["venue"], block["design"])
        groups[key].append(block)
    summaries = []
    for key, rows in sorted(groups.items()):
        aa = [row for row in rows if row["kind"] == "aa" and row["exclusion"] is None]
        sessions = defaultdict(list)
        reset_values = defaultdict(list)
        for row in aa:
            block_latencies = []
            for leg in row["legs"]:
                reset_values[leg["reset_id"]].extend(leg["latencies_ns"])
                block_latencies.extend(leg["latencies_ns"])
            sessions[row["session_id"]].append(median(block_latencies))
        summaries.append({
            "stratum": list(key), "assigned_blocks": len(rows),
            "evidence_status": "INSUFFICIENT" if any(_cohort_key(row) in missing for row in rows) else "MATCHED",
            "excluded_blocks": len([row for row in rows if row["exclusion"] is not None]),
            "aa_blocks": [row["block_id"] for row in aa],
            "within_reset_range_ns": {key: max(values) - min(values)
                                      for key, values in sorted(reset_values.items())},
            "block_medians_by_session_ns": dict(sorted(sessions.items())),
            "session_medians_ns": {key: median(values) for key, values in sorted(sessions.items())},
        })
    return summaries


def verify(inputs, *, pins, archive=None):
    """Verify all six input seals against trusted pins, then derive a receipt.

    Live verification also reopens source coordinates in the supplied archive.
    The caller retains control of dispatch and the RAM gate.
    """
    _need(inputs.keys() == pins.keys() == _INPUTS.keys(), "venue.authority.pins", "inputs",
          sorted(inputs))
    records = {}
    for name, schema in _INPUTS.items():
        seal = inputs[name]
        _need(isinstance(seal, Seal) and seal.digest == pins[name],
              "venue.authority.digest", name, pins[name])
        try:
            records[name] = seal.record(schema)
        except ValueError as exc:
            raise VenueError("venue.binding.schema", name, schema) from exc
    try:
        return _verify_records(inputs, pins, records, archive)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise VenueError("venue.binding.malformed", "input", str(exc)) from exc


def _verify_records(inputs, pins, records, archive):
    registration, guards, incumbent = (records[key] for key in ("registration", "guards", "incumbent"))
    plan = registration["plan"]
    _need(isinstance(archive, Archive) or (archive is None and plan["origin"] == "fixture"),
          "venue.authority.archive", "inputs", plan["origin"])
    blocks = [{key: value for key, value in row.items() if key not in {"legs", "order"}}
              for row in registration["blocks"]]
    expected = register(plan, blocks, guards=inputs["guards"], incumbent=inputs["incumbent"])
    _need(expected == inputs["registration"], "venue.binding.plan", "registration", expected.digest)
    actors = guards["owner"], guards["observer"], guards["capture"], guards["incumbent_observer"]
    _need(len(set(actors)) == len(actors) and all(map(_id, actors)) and actors[0] == plan["owner"],
          "venue.authority.independence", "guards", list(actors))
    ids = guards["guard_ids"]
    _need(isinstance(ids, list) and bool(ids) and all(map(_id, ids)) and ids == sorted(set(ids)),
          "venue.binding.guards", "guards", ids)
    sources = {}
    _need(incumbent["owner"] == guards["owner"] and incumbent["producer"] == actors[3]
          and incumbent["route_sha256"] == plan["route_sha256"]
          and incumbent["protocol_sha256"] == plan["protocol_sha256"]
          and incumbent["guards_sha256"] == pins["guards"] and incumbent["origin"] == plan["origin"]
          and incumbent["control_run_id"] != plan["run_id"] and _id(incumbent["control_run_id"])
          and _sha(incumbent["raw_stages_sha256"]) and _sha(incumbent["repeatability_sha256"])
          and incumbent["status"] == "COMPLETE",
          "venue.incumbent.control", "incumbent", incumbent)
    _source(incumbent, sources, actors[3], "incumbent", "incumbent")
    capture, observed = records["capture"], records["observations"]
    for record, actor in ((capture, actors[2]), (observed, actors[1])):
        _need(record["run_id"] == plan["run_id"] and record["registration_sha256"] == pins["registration"]
              and record["producer"] == actor and record["origin"] == plan["origin"],
              "venue.binding.capture", actor, record.get("run_id"))
    binding = observed["binding"]
    _need(_id(binding["boot"]) and _uint(binding["time_ns_inode"]) and binding["time_ns_inode"] > 0
          and _uint(binding["clock_tick_ns"]) and 0 < binding["clock_tick_ns"] <= plan["max_clock_tick_ns"]
          and isinstance(binding["owner_identity"], list) and len(binding["owner_identity"]) == 4,
          "venue.clock.binding", "observations", binding)
    _boot_clock(binding, {**binding, "plan": plan}, "observations")
    _source(binding, sources, actors[1], "owner", "binding")
    bound = {**binding, "plan": plan, "observer": actors[1], "capture": actors[2]}
    leases = _index(observed["leases"], "lease_id", "venue.lease.identifier")
    _need(leases.keys() == {row["lease_id"] for row in blocks}, "venue.lease.coverage", "leases", sorted(leases))
    for lease in leases.values():
        _source(lease, sources, actors[1], lease["lease_id"], "lease")
    captured = _index(capture["blocks"], "block_id", "venue.schedule.capture_block")
    witnessed = _index(observed["blocks"], "block_id", "venue.schedule.observed_block")
    _need(captured.keys() == witnessed.keys() == {row["block_id"] for row in blocks},
          "venue.schedule.block_coverage", "blocks", [sorted(captured), sorted(witnessed)])
    journal = records["journal"]
    provenance = journal.get("clock_provenance")
    if "clock_kind" in plan or provenance is not None:
        _need(isinstance(provenance, dict) and provenance.get("clock_kind") == plan.get("clock_kind"),
              "venue.clock.domain", "journal", provenance)
        _boot_clock(provenance, bound, "journal")
    attempts = _journal(journal["rows"], bound)
    verified = [_check_block_rows(row, captured[row["block_id"]], witnessed[row["block_id"]],
                                  leases[row["lease_id"]], bound, attempts, sources)
                for row in registration["blocks"]]
    _need(not attempts, "venue.witness.unregistered_attempt", "journal", sorted(attempts))
    _check_isolation(verified)
    if archive is not None:
        _verify_source_cuts(archive, sources)
    missing = _baseline(verified)
    diagnoses = [VenueError(predicate, key[len(_STRATUM) + 2], list(key)).diagnosis
                 for key, predicates in missing.items() for predicate in predicates]
    status = "INSUFFICIENT" if missing else ("READY" if plan["origin"] == "live" else "FIXTURE")
    return _seal(RECEIPT, {
        "run_id": plan["run_id"], "origin": plan["origin"], "phase": plan["phase"], "status": status,
        "diagnoses": diagnoses, "inputs": dict(pins), "guard_ids": ids, "clock": binding,
        "leases": list(leases.values()), "blocks": verified, "strata": _descriptive(verified, missing),
    })


def verify_receipt(receipt, inputs, *, pins, archive=None):
    """Rebuild a receipt before giving it to a consumer."""
    expected = verify(inputs, pins=pins, archive=archive)
    _need(receipt == expected, "venue.binding.receipt", "receipt", expected.digest)
    return expected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("store", type=Path, help="directory of content-addressed sealed inputs")
    parser.add_argument("pins", type=Path, help="trusted JSON map of input names to seal digests")
    parser.add_argument("--replay", help="rebuild and compare this existing receipt digest")
    parser.add_argument("--archive", type=Path, help="work archive of sealed venue evidence")
    parser.add_argument("--max-cut-bytes", type=int)
    parser.add_argument("--disk-reserve-bytes", type=int)
    args = parser.parse_args(argv)
    try:
        archive = (Archive(args.archive, {}, max_cut_bytes=args.max_cut_bytes,
                           disk_reserve_bytes=args.disk_reserve_bytes)
                   if args.archive is not None else None)
        pins = json.loads(args.pins.read_bytes())
        inputs = {name: read(args.store, pins[name]) for name in _INPUTS}
        if args.replay:
            receipt = verify_receipt(read(args.store, args.replay), inputs, pins=pins, archive=archive)
        else:
            receipt = verify(inputs, pins=pins, archive=archive)
            publish(args.store, receipt)
    except VenueError as exc:
        print(json.dumps({"status": "BLOCKED", "diagnosis": exc.diagnosis}, sort_keys=True))
        return 2
    except (OSError, ValueError, TypeError, KeyError) as exc:
        diagnosis = VenueError("venue.authority.input", "store", str(exc)).diagnosis
        print(json.dumps({"status": "BLOCKED", "diagnosis": diagnosis}, sort_keys=True))
        return 2
    record = receipt.record(RECEIPT)
    print(json.dumps({"receipt_sha256": receipt.digest, "status": record["status"]}, sort_keys=True))
    return 2 if record["status"] == "INSUFFICIENT" else 0


if __name__ == "__main__":
    raise SystemExit(main())


def _c1_ram_boundary(memtotal_kib, incumbents):
    if not _uint(memtotal_kib) or memtotal_kib == 0 or not _uint(incumbents):
        raise ValueError("invalid_c1_ram_inputs")
    return min(20 * 1024 * 1024, memtotal_kib // 4) + 512 * 1024 * incumbents


def replay_c1_queue(spec, evidence):
    """Replay a paused FIFO and independently reconcile native reservation changes."""
    from engine.lifecycle.stages import C1_DRAIN_NS, C1_OPERATION_NS

    offers = _index(spec["offers"], "occurrence", "c1.schedule.queue_offer")
    rows = _index(evidence["receipts"], "occurrence", "c1.schedule.queue_receipt")
    capacity, resume = spec["capacity"], spec["resume_ns"]
    offered = list(offers.values())
    if (not offered or not _uint(capacity) or capacity == 0 or not _uint(resume)
            or any(not _id(identity) or not _uint(charge) for identity, charge in spec["incumbents"].items())
            or any(not _uint(row["offered_ns"]) or row["offered_ns"] >= resume
                   or not _uint(row["reserved_bytes"]) or row["reserved_bytes"] == 0
                   or not _sha(row["artifact_sha256"]) or not _id(row["reservation"])
                   for row in offered)
            or [row["offered_ns"] for row in offered] != sorted(row["offered_ns"] for row in offered)
            or len({row["reservation"] for row in offered}) != len(offered)):
        raise ValueError("invalid_paused_queue_registration")
    foreign = {row["reservation"] for row in offered} & spec["incumbents"].keys()
    if foreign:
        raise ValueError(f"{min(foreign)}:queue_reservation_belongs_to_incumbent")
    accepted, overflow = list(offers)[:capacity], list(offers)[capacity:]
    issues = [(occurrence, "unassigned_queue_receipt") for occurrence in rows.keys() - offers.keys()]
    clock_ok = evidence["clock"] == spec["clock"]
    if not clock_ok:
        issues.append((spec["queue_id"], "queue_clock_mismatch"))
    expected_enqueue = [(occurrence, depth) for depth, occurrence in enumerate(accepted, 1)]
    expected_dequeue = [(occurrence, depth) for depth, occurrence in
                        zip(range(len(accepted) - 1, -1, -1), accepted)]
    for key, expected, before_resume in (("enqueue", expected_enqueue, True),
                                          ("dequeue", expected_dequeue, False)):
        actual = evidence[key]
        for index in range(max(len(actual), len(expected))):
            row = actual[index] if index < len(actual) else None
            wanted = expected[index] if index < len(expected) else None
            if (row is None or wanted is None or (row["occurrence"], row["depth"]) != wanted
                    or not _uint(row["depth"]) or not _uint(row["tick_ns"])
                    or not (offers[wanted[0]]["offered_ns"] <= row["tick_ns"])
                    or (row["tick_ns"] < resume) != before_resume
                    or index > 0 and (not _uint(actual[index - 1]["tick_ns"])
                                      or row["tick_ns"] < actual[index - 1]["tick_ns"])):
                subject = wanted[0] if wanted is not None else row["occurrence"]
                issues.append((subject, f"invalid_fifo_{key}"))
    dequeued = {row["occurrence"]: row["tick_ns"] for row in evidence["dequeue"]}
    fifo_failed = {subject for subject, reason in issues if reason.startswith("invalid_fifo_")}
    incumbents_ok = evidence["incumbents_after"] == spec["incumbents"]
    if not incumbents_ok:
        for reservation in spec["incumbents"].keys() | evidence["incumbents_after"].keys():
            if spec["incumbents"].get(reservation) != evidence["incumbents_after"].get(reservation):
                issues.append((reservation, "incumbent_charge_changed"))

    # A witnessed debit counts until refund even if that offer's disposition fails.
    reservation_stages = ("reserve", "native_start", "post_create_recheck", "native_gone", "refund")
    reservation_ticks, reservations = {}, {}
    for occurrence in accepted:
        if occurrence not in rows:
            continue
        offer = offers[occurrence]
        events = rows[occurrence]["reservation_events"]
        ticks = []
        for stage, event in zip(reservation_stages, events):
            tick = event["tick_ns"]
            if (event["stage"] != stage or not _uint(tick) or ticks and tick < ticks[-1]
                    or event["reservation"] != offer["reservation"]
                    or not _uint(event["bytes"]) or event["bytes"] != offer["reserved_bytes"]):
                break
            ticks.append(tick)
        reservation_ticks[occurrence] = ticks
        if ticks:
            refund = ticks[-1] if len(ticks) == len(events) == len(reservation_stages) else None
            reservations[occurrence] = ticks[0], refund

    dispositions, latencies = {}, []
    incumbent_count = len(spec["incumbents"])

    def floor(memtotal, tick, occurrence):
        active = sum(other != occurrence and debit <= tick and (refund is None or tick < refund)
                     for other, (debit, refund) in reservations.items()) if _uint(tick) else 0
        return _c1_ram_boundary(memtotal, incumbent_count + active)

    for occurrence, offer in offers.items():
        row = rows.get(occurrence)
        if row is None:
            issues.append((occurrence, "missing_queue_disposition"))
            dispositions[occurrence] = "outcome_unknown"
            continue
        receipt = row["receipt_ns"]
        timely = _uint(receipt) and 0 <= receipt - offer["offered_ns"] <= C1_OPERATION_NS
        if not timely:
            issues.append((occurrence, "queue_disposition_outside_horizon"))
        events = row["reservation_events"]
        ts = reservation_ticks.get(occurrence, ())
        before = len(issues)
        expects_reservation = False
        if occurrence in overflow:
            result = "queue_full"
            if not _uint(receipt) or receipt >= resume:
                issues.append((occurrence, "late_overflow_refusal"))
        elif row["native_artifact_sha256"] != offer["artifact_sha256"]:
            result = "wrong_artifact"
        else:
            pre_tick = ts[0] if ts else dequeued.get(occurrence)
            pre = row["pre_available_kib"]
            post = row["post_available_kib"]
            memtotal = row.get("memtotal_kib")
            if not _uint(memtotal) or memtotal == 0:
                issues.append((occurrence, "missing_memtotal_ram"))
                result = "outcome_unknown"
            elif not _uint(pre):
                issues.append((occurrence, "missing_pre_create_ram"))
                result = "outcome_unknown"
            elif pre < floor(memtotal, pre_tick, occurrence):
                result = "pre_create_ram_refusal"
            elif not _uint(post):
                issues.append((occurrence, "missing_post_create_ram"))
                result = "outcome_unknown"
            else:
                post_tick = ts[2] if len(ts) >= 3 else None
                result = ("verified" if post >= floor(memtotal, post_tick, occurrence)
                          else "post_create_ram_refusal")
                expects_reservation = True
        dequeue = dequeued.get(occurrence)
        if occurrence in accepted and (not _uint(dequeue) or not _uint(receipt) or receipt < dequeue):
            issues.append((occurrence, "disposition_before_dequeue"))
        reservation = offer["reservation"]
        if (bool(events) != expects_reservation
                or events and (len(ts) != len(events) or len(ts) != len(reservation_stages)
                               or not _uint(dequeue) or not _uint(receipt)
                               or ts[0] < dequeue or ts[2] > receipt
                               or (result != "verified" and ts[4] > receipt)
                               or ts[4] - ts[3] > C1_DRAIN_NS
                               or ts[4] - dequeue > C1_OPERATION_NS + C1_DRAIN_NS)):
            issues.append((reservation, "invalid_reservation_trace"))
        if row["disposition"] != result:
            issues.append((occurrence, f"expected_{result}"))
        if (clock_ok and incumbents_ok and occurrence not in fifo_failed
                and timely and len(issues) == before and result != "outcome_unknown"):
            dispositions[occurrence] = result
            latencies.append((occurrence, receipt - offer["offered_ns"]))
        else:
            dispositions[occurrence] = "outcome_unknown"
    return {"issues": tuple(sorted(set(issues))), "offered": len(offers),
            "admitted": len(accepted), "refusals": tuple(occurrence for occurrence in overflow
                    if dispositions[occurrence] == "queue_full"), "dispositions": dispositions,
            "latencies": tuple(latencies) if not issues else ()}


C1_WARMUP = 24
C1_MEASURED = 20
C1_CADENCE_NS = 100_000_000
C1_SENSITIVITY_BYTES_PER_CYCLE = 524_288
_C1_CENSUS = frozenset(("process", "fd", "mapping", "socket", "mount", "unlinked_inode",
                        "dev_shm", "lease", "reservation"))


def replay_c1_retirement(spec, evidence):
    """Reopen an explicit-stop census and localize holders and late refunds."""
    from engine.lifecycle.stages import C1_DRAIN_NS

    expected = _index(spec["objects"], "id", "c1.ownership.retirement_object")
    observed = _index(evidence["objects"], "id", "c1.ownership.census_object")
    if (not expected or not _uint(spec["stop_ns"]) or any(row["kind"] not in _C1_CENSUS
            or not _id(row["generation"]) for row in expected.values())
            or not any(row["kind"] == "reservation" for row in expected.values())):
        raise ValueError("invalid_retirement_registration")
    reservations = {identity: row["reserved_bytes"] for identity, row in expected.items()
                    if row["kind"] == "reservation"}
    if not all(map(_uint, reservations.values())):
        raise ValueError("invalid_retirement_reservation_bytes")
    issues, times = [], {}
    stop = spec["stop_ns"]
    deadline = stop + C1_DRAIN_NS
    if evidence["clock"] != spec["clock"]:
        issues.append((spec["occurrence"], "census_clock_mismatch"))
    for kind in sorted(_C1_CENSUS - set(evidence["coverage"])):
        issues.append((spec["occurrence"], f"census_coverage_missing:{kind}"))
    for identity, item in expected.items():
        row = observed.get(identity)
        if row is None or row["kind"] != item["kind"] or row["generation"] != item["generation"]:
            issues.append((identity, "missing_or_foreign_retirement_witness"))
            continue
        if row["present_before_stop"] is not True:
            issues.append((identity, "pre_stop_ownership_unverified"))
        closed = row["closed_ns"]
        if not _uint(closed) or closed < stop:
            issues.append((identity, f"retained_{item['kind']}"))
        elif closed > deadline:
            reason = "late_reservation_release" if item["kind"] == "reservation" else "late_retirement"
            issues.append((identity, reason))
        elif identity in reservations and (not _uint(row.get("released_bytes"))
                                           or row["released_bytes"] != reservations[identity]):
            issues.append((identity, "reservation_refund_mismatch"))
        else:
            times[identity] = closed
    issues.extend((identity, "unassigned_census_object") for identity in observed.keys() - expected.keys())
    holders = [times.get(identity) for identity, item in expected.items()
               if item["kind"] not in ("lease", "reservation")]
    for identity, item in expected.items():
        if identity in times and item["kind"] in ("lease", "reservation") and any(
            closed is None or closed > times[identity] for closed in holders
        ):
            issues.append((identity, "released_before_owners_closed"))
    settled = not issues
    return {"issues": tuple(sorted(issues)), "settled": settled,
            "registered_charge_bytes": sum(reservations.values()),
            "stop_to_retirement_ns": max(times.values()) - stop if settled else None}


def _c1_ols(values):
    from fractions import Fraction

    n = len(values)
    positions = range(n)
    total = sum(positions)
    return Fraction(n * sum(i * value for i, value in enumerate(values)) - total * sum(values),
                    n * sum(i * i for i in positions) - total * total)


def replay_c1_census(spec, evidence):
    """Reduce registered simultaneous offline census samples with exact OLS."""
    generations, cycles = set(spec["generations"]), evidence["cycles"]
    if (not generations or len(generations) != len(spec["generations"])
            or not all(map(_id, generations)) or not _uint(spec["max_skew_ns"])
            or spec["max_skew_ns"] > C1_CADENCE_NS):
        raise ValueError("invalid_census_generation_roster")
    assigned = spec["cycles"]
    if len(assigned) != C1_WARMUP + C1_MEASURED:
        raise ValueError("invalid_census_cycle_registration")
    cycles = _index(cycles, "id", "c1.schedule.census_cycle")
    issues = [(cycle, "unassigned_census_cycle") for cycle in cycles.keys() - {row["id"] for row in assigned}]
    if len({row["id"] for row in assigned}) != len(assigned):
        raise ValueError("duplicate_census_cycle_registration")
    settled, peaks, rss_anon, shmem, scope_peaks = [], [], [], [], []
    process_settled = defaultdict(list)
    process_peaks = defaultdict(int)
    for index, slot in enumerate(assigned):
        identity, expected_ticks = slot["id"], slot["peak_ticks_ns"]
        if (not expected_ticks or any(not _uint(tick) for tick in expected_ticks)
                or not _uint(slot["drain_deadline_ns"]) or expected_ticks[-1] > slot["drain_deadline_ns"]
                or any(next_tick - tick != C1_CADENCE_NS
                       for tick, next_tick in zip(expected_ticks, expected_ticks[1:]))
                or slot["phase"] != ("warmup" if index < C1_WARMUP else "measured")):
            raise ValueError(f"{identity}:invalid_census_cycle")
        cycle = cycles.get(identity)
        if cycle is None:
            issues.append((identity, "missing_census_cycle"))
            continue
        samples = cycle["peaks"]
        if (cycle["clock"] != spec["clock"] or [sample["tick_ns"] for sample in samples] != expected_ticks
                or not _uint(cycle["settled"]["tick_ns"])
                or not 0 <= cycle["settled"]["tick_ns"] - slot["drain_deadline_ns"] <= C1_CADENCE_NS):
            issues.append((identity, "census_phase_or_cadence_mismatch"))
            continue
        tree = []
        for sample in [*samples, cycle["settled"]]:
            processes = sample["processes"]
            owners = [row["generation"] for row in processes]
            if len(owners) != len(generations) or set(owners) != generations:
                issues.append((identity, "incomplete_or_duplicate_process_census"))
                break
            if (not _uint(sample["shmem_bytes"]) or not _uint(sample["scope_peak_bytes"])
                    or any(not _uint(sample["tick_ns"]) or not _uint(row["tick_ns"])
                           or abs(row["tick_ns"] - sample["tick_ns"]) > spec["max_skew_ns"]
                           or not _uint(row["pss_bytes"]) or not _uint(row["rss_anon_bytes"])
                           for row in processes)):
                issues.append((identity, "missing_or_unsynchronized_census_metric"))
                break
            tree.append(sum(row["pss_bytes"] for row in processes))
        else:
            if index >= C1_WARMUP:
                settled.append(tree[-1])
                peaks.append(max(tree))
                rss_anon.append(sum(row["rss_anon_bytes"] for row in cycle["settled"]["processes"]))
                shmem.append(cycle["settled"]["shmem_bytes"])
                scope_peaks.append(max(sample["scope_peak_bytes"] for sample in [*samples, cycle["settled"]]))
                for row in cycle["settled"]["processes"]:
                    process_settled[row["generation"]].append(row["pss_bytes"])
                for sample in [*samples, cycle["settled"]]:
                    for row in sample["processes"]:
                        generation = row["generation"]
                        process_peaks[generation] = max(process_peaks[generation], row["pss_bytes"])
    return {"issues": tuple(sorted(issues)), "measured_cycles": len(settled),
            "pss_slope": _c1_ols(settled) if not issues else None,
            "pss_peak_bytes": max(peaks) if not issues else None,
            "rss_anon_slope": _c1_ols(rss_anon) if not issues else None,
            "shmem_slope": _c1_ols(shmem) if not issues else None,
            "generation_pss": ({key: {"peak_bytes": process_peaks[key], "settled_slope": _c1_ols(values)}
                                for key, values in sorted(process_settled.items())} if not issues else None),
            "scope_peak_bytes": max(scope_peaks) if not issues else None}
