"""Offline C3 endpoint reducers over registered offers and independent evidence."""

from collections import defaultdict
from fractions import Fraction

from engine.agent.f1_qemu_desk import _slope
from engine.custody.archive import _digest, _integer
from engine.observation.stages import Coordinate, Tick, _opaque
from engine.observation.tail_metrics import TailDesign, TailEvent, TailGroup, TailSlot, TailWindow, reduce_tail
from engine.trials.stat_certificate import assigned_rank, canonical_bytes


CELLS = (
    "C3-useful-readiness",
    "C3-protected-reader-delivery",
    "C3-visible-wall-age-and-jank",
    "C3-frame-retirement",
    "C3-pty-and-byte-plane-throughput",
    "C3-long-session-retention-and-saturation",
    "C3-observer-cost-and-evidence-loss",
)
VIEWPORT_NS = 100_000_000
LAUNCH_NS = READER_NS = 30_000_000_000
STOP_NS = 5_000_000_000
WARMUP, MEASURED_CYCLES = 24, 20
PEAK_SAMPLE_NS = 100_000_000
LEAK_PLANT_BYTES = 1_048_576
LEAK_SENSITIVITY_BYTES = 524_288
SOURCE_RETIRED_REASON = "SOURCE_RETIRED_REASON"
ROLES = ("main", "renderer", "gpu", "utility")
DIRECTIONS = ("in", "out")
SHELL_RSS_CAPS = {"main": 200_000_000, "renderer": 370_000_000, "tree": 1_150_000_000}
SHELL_RSS_SPACING_NS = 5_000_000_000
SHELL_RSS_GATE_NS = 120_000_000_000
SHELL_EXIT_NS = 600_000_000_000


class C3EvidenceError(ValueError):
    """Malformed or unbound evidence cannot qualify a cell."""


def _require(condition, reason):
    if not condition:
        raise C3EvidenceError(reason)


def _index(rows, key, reason):
    _require(type(rows) is list, reason)
    indexed = {}
    for row in rows:
        identity = row[key]
        _require(_opaque(identity) and identity not in indexed, reason)
        indexed[identity] = row
    return indexed


def _result(issues=(), *, metrics=None):
    return {"status": "QUALIFIED" if not issues else "REJECTED",
            "issues": tuple(issues), "metrics": {} if metrics is None else metrics}


def _rate(count, duration):
    _require(_integer(duration, 1), "invalid_charged_window")
    return Fraction(count * 1_000_000_000, duration)


def _bound(spec, row):
    return (row.get("witness"), row.get("clock")) == (spec["witness"], spec["clock"])


def _matches(expected, observed, *keys):
    return all(key in observed and type(observed[key]) is type(expected[key])
               and canonical_bytes(observed[key]) == canonical_bytes(expected[key]) for key in keys)


def _readback_bytes(row, field):
    encoded = row[field]
    _require(type(encoded) is str and len(encoded) % 2 == 0, "invalid_readback_bytes")
    raw = bytes.fromhex(encoded)
    _require(len(encoded) == 2 * len(raw), "invalid_readback_bytes")
    return raw


def _viewport(spec, offer, row):
    if row is None:
        return "missing_viewport_witness", None
    if (not _bound(spec, row) or row.get("reader") != "srf-fbread"
            or row.get("format") != "XWD" or row.get("backend") not in ("X11", "Xvfb")
            or row["backend"] != spec["backend"] or row.get("visible") is not True):
        return "unbound_viewport_witness", None
    keys = ("viewport", "tile", "generation", "occurrence", "crop", "dpi", "zoom", "transform")
    _require(_opaque(*(offer[key] for key in ("viewport", "tile", "occurrence", "zoom", "transform")))
             and _integer(offer["generation"]) and _integer(offer["dpi"], 1), "invalid_viewport_registration")
    crop = offer["crop"]
    _require(type(crop) is list and len(crop) == 4, "invalid_viewport_crop")
    if not _matches(offer, row, *keys):
        return "wrong_viewport_or_marker_identity", None
    x, y, width, height = crop
    _require(_integer(x) and _integer(y) and _integer(width, 1) and _integer(height, 1),
             "invalid_viewport_crop")
    pixels = _readback_bytes(row, "rgb24_hex")
    if len(pixels) != width * height * 3 or _digest(pixels) != offer["pixel_sha256"]:
        return "stale_or_wrong_pixels", None
    capture, trigger = offer["capture_ns"], offer["trigger_ns"]
    acquired, verified, uncertainty = row["acquired_ns"], row["verified_ns"], row["uncertainty_ns"]
    if (not all(_integer(tick) for tick in (capture, trigger, acquired, verified, uncertainty))
            or not trigger <= acquired <= verified or capture > acquired
            or acquired - uncertainty < max(trigger, capture)):
        return "unbound_viewport_clock", None
    latency = verified - trigger
    if latency + uncertainty > VIEWPORT_NS:
        return "viewport_horizon_exceeded", None
    return None, {"trigger_to_verified_ns": latency, "upper_ns": latency + uncertainty,
                  "sampled_age_ns": acquired - capture, "verified_age_ns": verified - capture}


def _readiness(spec, evidence, _):
    offer, launch = spec["offer"], evidence["launch"]
    _require(_opaque(spec["launcher"], offer["occurrence"], offer["action"])
             and _integer(offer["generation"]) and _integer(offer["trigger_ns"]),
             "invalid_readiness_registration")
    _require(_bound(spec, launch) and launch["occurrence"] == offer["occurrence"]
             and launch["launcher"] == spec["launcher"] != spec["product"], "unbound_launch")
    names = ("launch_ns", "window_show_ns", "core_ns", "adapter_ns", "preload_ns",
             "receiver_ns", "mount_ns", "renderer_ready_ns")
    milestones = {name: launch.get(name) for name in names}
    start, launched = spec["launch_offer_ns"], milestones["launch_ns"]
    _require(_integer(start) and _integer(launched, start), "invalid_launch_clock")
    metrics = {"milestones": milestones, "launch_to_useful_ns": None}
    ready = milestones["renderer_ready_ns"]
    if ready is None or ready > offer["trigger_ns"]:
        return _result(((offer["occurrence"], "renderer_ready_pending_at_trigger"),), metrics=metrics)
    _require(all(_integer(tick, launched) and tick <= ready for tick in milestones.values()),
             "invalid_readiness_milestones")
    action = evidence.get("action")
    if (action is None or not _bound(spec, action)
            or not _matches(offer, action, "occurrence", "generation", "trigger_ns", "action")):
        return _result(((offer["occurrence"], "action_unverified"),), metrics=metrics)
    row = evidence.get("viewport")
    issue, pixel = _viewport(spec, offer, row)
    if issue is None and row["verified_ns"] + row["uncertainty_ns"] - start > LAUNCH_NS:
        issue = "launch_horizon_exceeded"
    if issue:
        return _result(((offer["occurrence"], issue),), metrics=metrics)
    metrics.update(pixel, launch_to_useful_ns=row["verified_ns"] - start)
    return _result(metrics=metrics)


def _readers(spec, evidence, _):
    roster = _index(spec["readers"], "reader", "invalid_reader_roster")
    receipts = _index(evidence["receipts"], "reader", "duplicate_reader_receipt")
    _require(roster and roster.keys() >= receipts.keys(), "unassigned_reader")
    start, end = spec["published_ns"], spec["window_end_ns"]
    _require(_integer(start) and _integer(end, start + 1), "invalid_reader_window")
    _require(_bound(spec, evidence["queue"]), "unbound_reader_queue")
    queue = evidence["queue"]
    _require(_integer(spec["queue_capacity"], 1) and _integer(queue["peak"])
             and _integer(queue["remaining"]), "invalid_reader_queue")
    issues, verified, useful = [], [], 0
    for reader, assigned in roster.items():
        _require(_opaque(assigned["occurrence"], assigned["verifier"])
                 and _integer(assigned["generation"]), "invalid_reader_registration")
        width, height = assigned["dimensions"]
        _require(_integer(width, 1) and _integer(height, 1), "invalid_reader_dimensions")
        row = receipts.get(reader)
        if row is None:
            issues.append((reader, "assigned_reader_missing"))
            continue
        raw = _readback_bytes(row, "rgb24_hex")
        if (not _bound(spec, row) or row.get("verifier") != assigned["verifier"]
                or assigned["verifier"] == spec["product"]
                or not _matches(assigned, row, "occurrence", "generation", "dimensions")
                or not all(_integer(dimension, 1) for dimension in row["dimensions"])):
            issues.append((reader, "reader_identity_mismatch"))
        elif len(raw) != width * height * 3 or _digest(raw) != assigned["sha256"]:
            issues.append((reader, "rgb24_digest_or_dimensions_mismatch"))
        elif (not _integer(row["verified_ns"], start)
              or row["verified_ns"] > min(start + READER_NS, end)):
            issues.append((reader, "reader_horizon_exceeded"))
        else:
            verified.append(row["verified_ns"] - start)
            useful += len(raw)
    holders = queue["holders"]
    _require(holders.keys() == {"source_leases", "downstream_buffers", "ring_mappings"}
             and all(type(ids) is list and all(_opaque(item) for item in ids) for ids in holders.values()),
             "incomplete_reader_census")
    if queue["peak"] > spec["queue_capacity"] or queue["remaining"] or any(holders.values()):
        issues.append(("queue", "reader_queue_not_drained_or_over_capacity"))
    return _result(issues, metrics={"assigned": len(roster), "verified": len(verified),
                                    "missing": len(roster) - len(verified),
                                    "queue_peak": queue["peak"], "holders": holders,
                                    "all_readers_ns": max(verified) if len(verified) == len(roster) else None,
                                    "verified_bytes": useful, "bytes_per_second": _rate(useful, end - start)})


def _wall(spec, evidence, digest):
    offers = _index(spec["offers"], "occurrence", "invalid_wall_roster")
    rows = _index(evidence["viewports"], "occurrence", "duplicate_viewport_witness")
    _require(offers.keys() >= rows.keys(), "unassigned_viewport")
    acks = evidence["acks"]
    _require(type(acks) is list and all(_opaque(occurrence) and occurrence in offers for occurrence in acks),
             "unassigned_viewport_ack")
    acks = set(acks)
    start, end = Tick(spec["clock"], spec["start_ns"]), Tick(spec["clock"], spec["end_ns"])
    group = TailGroup(spec["block"], spec["arm"], spec["lease"], "visible", "wall")
    segments, sequences, diagnosed = defaultdict(int), defaultdict(int), {}
    slots, events, issues, timely, gaps = [], [], [], [], []
    episodes, latest_generations = defaultdict(list), {}
    prior_triggers, prior_captures, prior_acquired = {}, {}, {}
    ages, hidden = {}, 0
    worker_slots, worker_events, worker_windows = defaultdict(list), defaultdict(list), defaultdict(list)
    for occurrence, offer in offers.items():
        _require(offer["visibility"] in ("visible", "hidden", "folded"), "invalid_visibility")
        tile, generation = offer["tile"], offer["generation"]
        _require(_opaque(tile) and _integer(generation, latest_generations.get(tile, 0))
                 and _integer(offer["trigger_ns"], start.ns) and offer["trigger_ns"] <= end.ns,
                 "invalid_wall_offer_or_generation")
        if tile in latest_generations and latest_generations[tile] != generation:
            diagnosed.pop(tile, None)
        latest_generations[tile] = generation
        worker = f"{tile}:{generation}"
        trigger, capture = offer["trigger_ns"], offer["capture_ns"]
        previous_capture = prior_captures.get(worker, 0)
        _require(trigger >= prior_triggers.get(tile, start.ns) and _integer(capture, previous_capture),
                 "wall_offer_time_reversed_or_invalid")
        prior_triggers[tile] = trigger
        prior_captures[worker] = capture
        if offer["visibility"] != "visible":
            hidden += 1
            segments[offer["tile"]] += 1
            diagnosed.pop(offer["tile"], None)
            if occurrence in rows and rows[occurrence].get("visible") is True:
                issues.append((occurrence, "unexpected_visible_during_cut"))
            continue
        segment = str(segments[offer["tile"]])
        sequence = sequences[worker, segment]
        sequences[worker, segment] += 1
        slot = TailSlot(occurrence, worker, segment, sequence)
        slots.append(slot)
        worker_slots[worker].append(slot)
        episodes[worker, segment].append(occurrence)
        row = rows.get(occurrence)
        issue, pixel = _viewport(spec, offer, row)
        if issue is None and not start.ns <= offer["trigger_ns"] <= row["verified_ns"] <= end.ns:
            issue = "viewport_outside_wall_window"
        if issue:
            issues.append((occurrence, issue))
        else:
            acquired = row["acquired_ns"]
            # Episode cuts reset gap accounting. Acquisition order follows the tile's clock.
            _require(acquired >= prior_acquired.get(tile, start.ns), "visible_witness_time_reversed")
            prior_acquired[tile] = acquired
            previous = diagnosed.get(tile)
            if previous is not None and previous[0] == worker:
                gaps.append((previous[2], occurrence, acquired - previous[1]))
            diagnosed[tile] = worker, acquired, occurrence
            ages[occurrence] = pixel
            timely.append((occurrence, pixel["trigger_to_verified_ns"]))
        # TAIL coordinates address a derived one-row operand. Its parent is the
        # pinned capture, and its occurrence resolves the original fixture row.
        operand = canonical_bytes({"capture_sha256": digest, "occurrence": occurrence, "fault": issue})
        # A miss has a registered offer tick but no verified endpoint.
        endpoint = trigger if issue else row["verified_ns"]
        event = TailEvent(group, spec["witness"], occurrence, slot.worker, segment, sequence,
                          Coordinate(_digest(operand), 1), Tick(spec["clock"], trigger),
                          Tick(spec["clock"], endpoint), missed_visible=issue is not None)
        events.append(event)
        worker_events[worker].append(event)
    _require(slots, "no_visible_assignments")
    windows = []
    for (worker, segment), occurrences in episodes.items():
        window = TailWindow(f"{worker}:{segment}", tuple(occurrences))
        windows.append(window)
        worker_windows[worker].append(window)
    design = TailDesign(group, spec["witness"], "medicion.c3.fixture/v1", start, end,
                        tuple(sorted(worker_slots)), tuple(slots), tuple(windows), None)
    tails = reduce_tail(design, events)
    worker_tails = {}
    for worker in design.workers:
        worker_design = TailDesign(group, spec["witness"], design.native_schema, start, end, (worker,),
                                   tuple(worker_slots[worker]), tuple(worker_windows[worker]), None)
        worker_tail = reduce_tail(worker_design, worker_events[worker])
        worker_tails[worker] = {"assigned": worker_tail.assigned, "missed_fraction": worker_tail.frequency,
                                "longest_missed_run": worker_tail.longest_run}
    final_ages = {worker: end.ns - offers[occurrence]["capture_ns"]
                  for worker, _, occurrence in diagnosed.values()}
    return _result((*issues, *tails.issues), metrics={
        "assigned_visible": tails.assigned, "scheduled_hidden": hidden, "missed": tails.observed_exceedances,
        "missed_fraction": tails.frequency, "longest_missed_run": tails.longest_run,
        "worst_episode_missed_fraction": tails.concentration,
        "tail_by_tile_generation": worker_tails,
        "run_occurrences": tuple(run.occurrences for run in tails.runs),
        "assigned_p95": assigned_rank(timely, tails.assigned, Fraction(95, 100), common_censoring=False),
        "age_by_occurrence": ages, "verified_update_gaps_ns": gaps, "last_marker_age_ns": final_ages,
        "verified_frames_per_second": _rate(len(timely), end.ns - start.ns),
        "ack_gaps": tuple(occurrence for occurrence in offers if occurrence not in acks
                          and offers[occurrence]["visibility"] == "visible"),
    })


def _retirement(spec, evidence, _):
    pending, close, reopen = (evidence[key] for key in ("pending", "census", "reopen"))
    _require(all(_bound(spec, row) and row["occurrence"] == spec["occurrence"]
                 for row in (pending, close, reopen)), "unbound_retirement_census")
    command = spec["command_ns"]
    leases = spec["leases"]
    _require(_opaque(spec["occurrence"], spec["pending_phase"]) and _integer(spec["generation"]),
             "invalid_retirement_registration")
    _require(leases.keys() == {"source", "display"} and _opaque(*leases.values())
             and len(set(leases.values())) == 2,
             "invalid_registered_leases")
    _require(spec["command"] in ("stop", "detach", "fold", "hide") and _integer(command)
             and _matches(spec, pending, "generation") and _matches(spec, close, "generation")
             and pending["leases"] == leases and _integer(pending["ns"]) and pending["ns"] <= command
             and pending["phase"] == spec["pending_phase"], "in_flight_frame_unproven")
    if spec["command"] != "stop":
        _require(_integer(spec["drain_ns"], 1), "invalid_retirement_clock")
    deadline = command + (STOP_NS if spec["command"] == "stop" else spec["drain_ns"])
    _require(_integer(deadline, command + 1) and _integer(close["ns"], command)
             and _integer(reopen["ns"], close["ns"]), "invalid_retirement_clock")
    releases = _index(evidence["releases"], "kind", "duplicate_lease_release")
    _require(leases.keys() >= releases.keys(), "foreign_lease_release")
    retired, issues = {}, []
    for kind, lease in leases.items():
        row = releases.get(kind)
        if (row is None or not _bound(spec, row) or row["occurrence"] != spec["occurrence"]
                or not _matches(spec, row, "generation") or row["lease"] != lease
                or row["reason"] != (SOURCE_RETIRED_REASON if kind == "source" else "display_retired")
                or not _integer(row["ns"], command) or row["ns"] > min(deadline, close["ns"])):
            issues.append((lease, "lease_release_unproven"))
        else:
            retired[kind] = row["ns"]
    read = evidence["read_complete"]
    _require(_bound(spec, read) and read["occurrence"] == spec["occurrence"]
             and _matches(spec, read, "generation") and _integer(read["ns"], command),
             "read_terminal_missing_or_unbound")
    if read["ns"] > close["ns"] or (
        "display" in retired and retired["display"] < read["ns"]
    ):
        issues.append((leases["display"], "closed_during_in_flight_read"))
    held = close["holders"]
    _require(held.keys() == {"ports", "fds", "mappings", "leases"}
             and all(type(ids) is list and all(_opaque(item) for item in ids) for ids in held.values()),
             "incomplete_retirement_census")
    if any(held.values()) or close["ns"] > deadline:
        issues.append((spec["occurrence"], "holders_or_late_census"))
    if (not _integer(reopen["generation"], spec["generation"] + 1)
            or reopen.get("late_old_output") is not False):
        issues.append((spec["occurrence"], "stale_reopen"))
    return _result(issues, metrics={"source_release_ns": retired.get("source"),
                                    "display_release_ns": retired.get("display"), "holders": held,
                                    "retirement_ns": None if issues else close["ns"] - command})


def _pty(spec, evidence, _):
    generation, start, end = spec["generation"], spec["start_ns"], spec["end_ns"]
    detach = evidence["detach_ns"]
    _require(_opaque(spec["attachment"]) and _integer(generation), "invalid_pty_registration")
    _require(_integer(start) and _integer(detach, start + 1) and _integer(end, detach)
             and _integer(spec["drain_ns"], 1), "invalid_pty_window")
    assigned = _index(spec["ranges"], "range_id", "duplicate_assigned_byte_range")
    terminals = _index(evidence["terminals"], "range_id", "duplicate_byte_terminal")
    acks = _index(evidence["acks"], "ack_id", "duplicate_ack")
    _require(assigned, "empty_byte_roster")
    _require(assigned.keys() >= terminals.keys(), "unassigned_byte_terminal")
    offsets = dict.fromkeys(DIRECTIONS, 0)
    prior_offer_ns = dict.fromkeys(DIRECTIONS, start)
    prior_verified_ns = dict.fromkeys(DIRECTIONS, start)
    verified = dict.fromkeys(DIRECTIONS, 0)
    credited = dict.fromkeys(DIRECTIONS, 0)
    dispositions, issues = {}, []
    for identity, row in assigned.items():
        direction, offset, length = row["direction"], row["offset"], row["length"]
        _require(direction in DIRECTIONS and _integer(offset) and offset == offsets[direction]
                 and _integer(length, 1) and _integer(row["offered_ns"], prior_offer_ns[direction])
                 and row["offered_ns"] < detach, "invalid_ordered_byte_roster")
        prior_offer_ns[direction] = row["offered_ns"]
        offsets[direction] += length
        terminal = terminals.get(identity)
        dispositions[identity] = "unresolved"
        if (terminal is None or not _bound(spec, terminal) or not _matches(spec, terminal, "generation")
                or not _integer(terminal["ns"], row["offered_ns"])
                or terminal["ns"] > detach + spec["drain_ns"]):
            issues.append((identity, "byte_terminal_unproven"))
            continue
        if terminal["status"] == "discarded" and terminal["ns"] >= detach:
            dispositions[identity] = "discarded"
            continue
        if (terminal["status"] != "verified" or terminal["ns"] >= detach
                or terminal["transcript_source"] != spec["transcript_source"]
                or terminal["target_source"] != spec["target_source"]):
            issues.append((identity, "independent_pty_readback_unproven"))
            continue
        transcript = _readback_bytes(terminal, "transcript_hex")
        target = _readback_bytes(terminal, "target_hex")
        if len(transcript) != length or transcript != target or _digest(transcript) != row["sha256"]:
            issues.append((identity, "pty_transcript_or_target_mismatch"))
            continue
        if offset != verified[direction]:
            issues.append((identity, "noncontiguous_pty_delivery"))
            continue
        if terminal["ns"] < prior_verified_ns[direction]:
            issues.append((identity, "pty_verified_time_reversed"))
            continue
        prior_verified_ns[direction] = terminal["ns"]
        verified[direction] += length
        dispositions[identity] = "verified"

    if not any(verified.values()):
        issues.append((spec["attachment"], "no_verified_pty_bytes"))
    drain = evidence["drain"]
    parked = evidence["parked"]
    _require(_bound(spec, drain) and _bound(spec, parked)
             and _matches(spec, drain, "generation") and _matches(spec, parked, "generation")
             and _integer(parked["ns"], start) and parked["ns"] < detach
             and _integer(parked["pending_bytes"])
             and _integer(parked["uncredited_bytes"]), "unbound_pty_census")

    stale, ack_latencies = 0, {}
    prior_ack_ns = dict.fromkeys(DIRECTIONS, start)
    parked_credit = dict.fromkeys(DIRECTIONS, 0)
    for ack_id, ack in acks.items():
        direction = ack["direction"]
        _require(direction in DIRECTIONS and _integer(ack["ns"], prior_ack_ns[direction])
                 and _integer(ack["generation"]) and _integer(ack["new_credit"])
                 and _integer(ack["through_offset"]), "invalid_ack")
        prior_ack_ns[direction] = ack["ns"]
        if ack["generation"] != generation:
            stale += 1
            if ack["new_credit"]:
                issues.append((ack_id, "stale_or_detached_ack_credited"))
            continue
        newly_credited = ack["through_offset"] - credited[direction]
        if newly_credited != ack["new_credit"] or ack["through_offset"] > offsets[direction]:
            issues.append((ack_id, "ack_credit_outside_offered_range"))
            continue
        if ack["ns"] >= detach:
            if newly_credited > 0:
                issues.append((ack_id, "stale_or_detached_ack_credited"))
            continue
        if newly_credited:
            crossed = [row for row in assigned.values() if row["direction"] == direction
                       and row["offset"] < ack["through_offset"]
                       and credited[direction] < row["offset"] + row["length"]]
            latest_offer = max(row["offered_ns"] for row in crossed)
            if ack["ns"] < latest_offer:
                issues.append((ack_id, "ack_precedes_offered_bytes"))
                continue
            if any(dispositions[row["range_id"]] != "verified" for row in crossed):
                issues.append((ack_id, "ack_credits_unverified_bytes"))
                continue
            ack_latencies[ack_id] = ack["ns"] - latest_offer
        credited[direction] = ack["through_offset"]
        if ack["ns"] <= parked["ns"]:
            parked_credit[direction] = ack["through_offset"]

    offered_at_park = [row for row in assigned.values() if row["offered_ns"] <= parked["ns"]]
    pending_at_park = sum(row["length"] for row in offered_at_park
                          if dispositions[row["range_id"]] != "verified"
                          or terminals[row["range_id"]]["ns"] > parked["ns"])
    uncredited_at_park = sum(row["length"] for row in offered_at_park) - sum(parked_credit.values())
    if (parked["pending_bytes"], parked["uncredited_bytes"]) != (pending_at_park, uncredited_at_park):
        issues.append((spec["attachment"], "parked_pty_watermark_mismatch"))
    _require(drain["holders"].keys() == {"child", "pipes", "ports", "pending_buffers"}
             and all(type(ids) is list and all(_opaque(item) for item in ids)
                     for ids in drain["holders"].values()), "incomplete_pty_drain")
    drain_ns = drain["ns"]
    drain_unsettled = (not _integer(drain_ns, detach) or drain_ns > detach + spec["drain_ns"]
                       or any(drain["holders"].values()))
    if drain_unsettled:
        issues.append((spec["attachment"], "pty_drain_unsettled"))
    return _result(issues, metrics={
        "verified_bytes": verified, "dispositions": dispositions, "ack_latency_ns": ack_latencies,
        "credited_bytes": credited, "stale_acks": stale,
        "observed_pending_high_water": parked["pending_bytes"],
        "observed_uncredited_high_water": parked["uncredited_bytes"],
        "bytes_per_second": {direction: _rate(count, end - start) for direction, count in verified.items()},
        "retirement_ns": None if drain_unsettled else drain_ns - detach,
    })


def _census(spec, sample):
    _require(_opaque(spec["boot_id"]) and _bound(spec, sample) and sample["boot_id"] == spec["boot_id"]
             and sample["complete"] is True, "incomplete_process_census")
    roster = {}
    for owner in spec["owners"]:
        identity = owner["pid"], owner["start_ticks"]
        _require(_integer(identity[0], 1) and _integer(identity[1])
                 and owner["role"] in ROLES and identity not in roster, "invalid_process_roster")
        roster[identity] = owner["role"]
    _require(set(roster.values()) == set(ROLES), "incomplete_process_role_roster")
    counts = {metric: dict.fromkeys((*ROLES, "tree"), 0) for metric in ("rss", "pss", "rss_anon")}
    seen = set()
    for row in sample["processes"]:
        identity = row["pid"], row["start_ticks"]
        _require(_integer(identity[0], 1) and _integer(identity[1]) and identity in roster
                 and identity not in seen and row["role"] == roster[identity],
                 "process_generation_mismatch")
        seen.add(identity)
        for metric, by_role in counts.items():
            _require(_integer(row[metric]), "process_memory_missing")
            by_role[row["role"]] += row[metric]
            by_role["tree"] += row[metric]
    _require(seen == roster.keys(), "missing_process_generation")
    return counts


def _retention(spec, evidence, _):
    if spec["cohort"] == "ac14-shell-rss":
        return _shell_rss(spec, evidence)
    cycles = evidence["cycles"]
    _require(spec["cohort"] in ("shell-only", "connected"), "invalid_retention_cohort")
    if type(cycles) is not list or len(cycles) != WARMUP + MEASURED_CYCLES:
        return _result((("cycles", "truncated_retention_cohort"),), metrics={"slope": None})
    peaks = {metric: dict.fromkeys((*ROLES, "tree"), 0) for metric in ("rss", "pss", "rss_anon")}
    settled, issues = [], []
    previous_drain = 0
    for index, row in enumerate(cycles):
        begin, stop, drained = row["start_ns"], row["stop_ns"], row["drained"]
        _require(_integer(row["cycle"]) and row["cycle"] == index and _integer(begin, previous_drain)
                 and _integer(stop, begin + PEAK_SAMPLE_NS) and _integer(drained["ns"], stop)
                 and drained["ns"] <= stop + STOP_NS, "wrong_cycle_or_post_stop_deadline")
        samples = row["samples"]
        ticks = [sample["ns"] for sample in samples]
        _require(ticks and ticks[0] == begin and ticks[-1] <= stop
                 and stop - ticks[-1] < PEAK_SAMPLE_NS and all(_integer(tick) for tick in ticks)
                 and all(b - a == PEAK_SAMPLE_NS for a, b in zip(ticks, ticks[1:])),
                 "incomplete_peak_sampling")
        for sample in samples:
            counts = _census(spec, sample)
            if index >= WARMUP:
                for metric, roles in counts.items():
                    for role, value in roles.items():
                        peaks[metric][role] = max(peaks[metric][role], value)
        held = drained["retained"]
        _require(held.keys() == {"fds", "mappings", "late_processes"}
                 and all(type(ids) is list and all(_opaque(item) for item in ids) for ids in held.values()),
                 "missing_holding_census")
        if any(held.values()):
            issues.append((index, "retained_owners"))
        drained_counts = _census(spec, drained)
        if index >= WARMUP:
            settled.append(drained_counts)
        previous_drain = drained["ns"]
    slopes = {metric: {role: _slope([row[metric][role] for row in settled]) for role in roles}
              for metric, roles in peaks.items()}
    if slopes["pss"]["tree"] >= LEAK_SENSITIVITY_BYTES or slopes["rss_anon"]["tree"] >= LEAK_SENSITIVITY_BYTES:
        issues.append(("tree", "settled_retention_detected"))
    return _result(issues, metrics={"cohort": spec["cohort"], "cycles": len(cycles), "peaks": peaks,
                                    "slope": slopes, "plateau": None})


def _shell_rss(spec, evidence):
    """Reduce the AC-14 aggregate RSS format as synthetic peak evidence."""
    _require(spec["configured_exit_ns"] == SHELL_EXIT_NS, "wrong_shell_exit_configuration")
    samples = evidence["samples"]
    _require(type(samples) is list, "invalid_shell_samples")
    ticks = [row["ns"] for row in samples]
    metrics = {"samples": len(samples), "peaks": None, "slope": None}
    if len(ticks) < 2:
        return _result((("samples", "empty_or_short_shell_cohort"),), metrics=metrics)
    if ticks != list(range(0, SHELL_RSS_GATE_NS + 1, SHELL_RSS_SPACING_NS)):
        return _result((("samples", "truncated_or_misaligned_shell_cohort"),), metrics=metrics)
    roles = (*SHELL_RSS_CAPS, "utility")
    for row in samples:
        values = row["rss_bytes"]
        _require(_bound(spec, row) and _integer(row["ns"]) and values.keys() == set(roles)
                 and all(_integer(value) for value in values.values()) and values["tree"] >= sum(
                     values[role] for role in ("main", "renderer", "utility")), "unbound_shell_sample")
    peaks = {role: max(row["rss_bytes"][role] for row in samples) for role in roles}
    issues = [(role, "shell_rss_cap_exceeded") for role, limit in SHELL_RSS_CAPS.items() if peaks[role] > limit]
    return _result(issues, metrics={**metrics, "peaks": peaks})


def _observer(spec, evidence, _):
    roster = _index(spec["offers"], "occurrence", "invalid_observer_roster")
    _require(roster, "empty_observer_roster")
    arms = spec["arms"]
    _require(arms.keys() == {"light", "detailed"} and _opaque(spec["scope"]),
             "invalid_observer_registration")
    duration = arms["light"]["window_ns"]
    _require(_integer(duration, 1) and _matches(arms["light"], arms["detailed"], "window_ns"),
             "unmatched_observer_windows")
    _require(arms["light"]["reset"] != arms["detailed"]["reset"], "shared_observer_reset")
    observations, rates, resources, wall_charges, issues = {}, {}, {}, {}, []
    for arm in ("light", "detailed"):
        expected, observed = arms[arm], evidence[arm]
        _require(_opaque(expected["reset"], expected["configuration"])
                 and _matches(expected, observed, "reset", "configuration", "window_ns")
                 and observed["scope"] == spec["scope"], "unmatched_observer_arm")
        rows = _index(observed["observations"], "occurrence", "duplicate_observer_occurrence")
        _require(roster.keys() >= rows.keys(), "unassigned_observer_row")
        _require(_integer(observed["producer_count"]) and observed["producer_count"] == len(roster),
                 "producer_roster_mismatch")
        end = observed["drain_ns"]
        _require(_integer(end, duration), "incomplete_observer_window")
        wall_charges[arm] = end
        observations[arm] = {}
        for occurrence, offer in roster.items():
            _require(_opaque(offer["marker"]) and _integer(offer["ns"]) and offer["ns"] <= duration,
                     "invalid_observer_offer")
            row = rows.get(occurrence)
            if (row is None or not _bound(spec, row) or row["marker"] != offer["marker"]
                    or not _integer(row["offered_ns"]) or row["offered_ns"] != offer["ns"]
                    or not _integer(row["acquired_ns"], offer["ns"])
                    or not _integer(row["verified_ns"], row["acquired_ns"])
                    or row["verified_ns"] > end):
                issues.append((arm, occurrence, "collector_evidence_missing_or_unbound"))
            else:
                observations[arm][occurrence] = row["verified_ns"] - offer["ns"]
        rates[arm] = _rate(len(observations[arm]), duration)
        resource = observed["resources"]
        _require(resource.keys() == {"product", "observer"} and all(
            values.keys() == {"cpu_ns", "rss_bytes", "fds", "output_bytes"}
            and all(_integer(value) for value in values.values()) for values in resource.values()
        ), "incomplete_observer_resource_census")
        resources[arm] = resource
    deltas = None if issues else {occurrence: observations["detailed"][occurrence] -
                                 observations["light"][occurrence] for occurrence in roster}
    resource_deltas = {owner: {metric: value - resources["light"][owner][metric]
                               for metric, value in detailed.items()}
                       for owner, detailed in resources["detailed"].items()}
    return _result(issues, metrics={"endpoint_delta_ns": deltas, "verified_rates": rates,
                                    "charged_wall_delta_ns": wall_charges["detailed"] - wall_charges["light"],
                                    "verified_rate_delta": None if issues else rates["detailed"] - rates["light"],
                                    "resources": resources, "resource_deltas": resource_deltas,
                                    "lost_rows": len(issues)})


_REDUCERS = dict(zip(CELLS, (_readiness, _readers, _wall, _retirement, _pty, _retention, _observer),
                     strict=True))


def reduce_fixture(cell, spec, evidence, *, evidence_sha256):
    """Reduce only exact fixture observations. The adapter verifies custody first."""
    _require(cell in _REDUCERS, "unregistered_c3_cell")
    try:
        _require(_opaque(spec["product"], spec["witness"], spec["clock"])
                 and spec["product"] != spec["witness"], "non_independent_or_unbound_witness")
        if cell == CELLS[4]:
            _require(_opaque(spec["transcript_source"], spec["target_source"])
                     and len({spec["product"], spec["transcript_source"], spec["target_source"]}) == 3,
                     "pty_witnesses_not_independent")
        return _REDUCERS[cell](spec, evidence, evidence_sha256)
    except C3EvidenceError:
        raise
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise C3EvidenceError("invalid_c3_operands") from exc
