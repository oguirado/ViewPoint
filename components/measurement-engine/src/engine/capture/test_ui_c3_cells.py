"""C3 offline acceptance and fault controls."""

from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from inspect import getsource

import pytest

from engine.capture import ui_c3_cells as c3
from engine.trials.stat_certificate import canonical_bytes
from engine.upstream import c3_ui_adapters
from engine.upstream.c3_ui_adapters import FIXTURE_SCHEMA, replay_fixture


READY, READERS, WALL, RETIRE, PTY, RETAIN, OBSERVE = c3.CELLS
MS = 1_000_000
PIXELS = b"\x1c\x31\x4f"
CLOCK = {"clock": "fixture-boot:time-ns:monotonic", "witness": "independent-fixture"}


def _sha(data):
    return sha256(data).hexdigest()


def _marker_pixels(offer):
    marker = canonical_bytes([offer[key] for key in ("viewport", "tile", "generation", "occurrence")])
    return sha256(marker).digest()[:3]


def _offer(occurrence, trigger):
    offer = {"occurrence": occurrence, "trigger_ns": trigger, "capture_ns": trigger - 1,
             "viewport": "viewer-output", "tile": "tile-a", "generation": 2, "crop": [3, 5, 1, 1],
             "dpi": 96, "zoom": "1/1", "transform": "identity", "visibility": "visible"}
    return {**offer, "pixel_sha256": _sha(_marker_pixels(offer))}


def _pixel(offer):
    return {**offer, **CLOCK, "format": "XWD", "reader": "srf-fbread", "backend": "Xvfb", "visible": True,
            "acquired_ns": offer["trigger_ns"] + 75 * MS, "verified_ns": offer["trigger_ns"] + 99 * MS,
            "uncertainty_ns": MS, "rgb24_hex": _marker_pixels(offer).hex()}


def _readiness():
    offer = {**_offer("ready", 250 * MS), "action": "mark-viewport"}
    launch = dict(zip(("launch_ns", "window_show_ns", "core_ns", "adapter_ns", "preload_ns",
                       "receiver_ns", "mount_ns", "renderer_ready_ns"),
                      (1, 30, 40, 45, 50, 60, 75, 120), strict=True))
    launch = {key: value * MS for key, value in launch.items()}
    return ({"offer": offer, "launch_offer_ns": 0, "launcher": "external-launcher", "backend": "Xvfb"},
            {"launch": {**launch, **CLOCK, "occurrence": "ready", "launcher": "external-launcher"},
             "action": {**offer, **CLOCK}, "viewport": _pixel(offer)})


def _readers():
    readers = [{"reader": f"reader-{index}", "verifier": f"oracle-{index}", "occurrence": "rgb24",
                "generation": 4, "dimensions": [1, 1], "sha256": _sha(PIXELS)}
               for index in range(8)]
    return ({"readers": readers, "published_ns": 0, "window_end_ns": c3.READER_NS,
             "queue_capacity": 8},
            {"queue": {**CLOCK, "peak": 8, "remaining": 0,
                       "holders": {"source_leases": [], "downstream_buffers": [], "ring_mappings": []}},
             "receipts": [{**row, **CLOCK, "rgb24_hex": PIXELS.hex(), "verified_ns": index + 10}
                          for index, row in enumerate(readers)]})


def _wall():
    offers = [_offer(f"wall-{index}", (index + 1) * 125 * MS) for index in range(6)]
    offers[2]["visibility"] = "folded"
    visible = [row for row in offers if row["visibility"] == "visible"]
    return ({"offers": offers, "block": "wall-reset", "arm": "A", "lease": "wall-lease",
             "backend": "Xvfb", "start_ns": 0, "end_ns": 900 * MS},
            {"viewports": [_pixel(row) for row in visible], "acks": [row["occurrence"] for row in visible]})


def _retirement():
    binding = {**CLOCK, "occurrence": "pending-frame", "generation": 3}
    leases = {"source": "src-3", "display": "display-3"}
    return ({"command": "stop", "command_ns": 10, "leases": leases, "generation": 3,
             "occurrence": "pending-frame", "pending_phase": "seqlock-recheck", "fixture_ingested_at_utc_ms": 0},
            {"pending": {**binding, "ns": 9, "leases": leases, "phase": "seqlock-recheck"},
             "read_complete": {**binding, "ns": 12},
             "releases": [{**binding, "kind": "source", "lease": leases["source"],
                           "reason": c3.SOURCE_RETIRED_REASON, "ns": 11},
                          {**binding, "kind": "display", "lease": leases["display"],
                           "reason": "display_retired", "ns": 14}],
             "census": {**binding, "ns": 15, "holders": {"ports": [], "fds": [], "mappings": [], "leases": []}},
             "reopen": {**binding, "ns": 16, "generation": 4, "late_old_output": False}})


def _pty():
    roster = [{"direction": direction, "range_id": identity, "offset": offset, "length": len(payload),
               "offered_ns": ns, "sha256": _sha(payload)}
              for direction, identity, offset, payload, ns in
              (("in", "in-0", 0, b"abc", 1), ("out", "out-0", 0, b"hello", 2),
               ("out", "out-pending", 5, b"!", 8))]
    sources = {"transcript_source": "ordered-transcript", "target_source": "target-readback"}
    binding = {**CLOCK, "generation": 4}
    return ({"ranges": roster, "start_ns": 0, "end_ns": 20, "drain_ns": 5, **sources,
             "attachment": "pty-attach", "generation": 4},
            {"detach_ns": 10,
             "terminals": [{**binding, **sources, "range_id": identity, "ns": 4, "status": "verified",
                            "transcript_hex": payload.hex(), "target_hex": payload.hex()}
                           for identity, payload in (("in-0", b"abc"), ("out-0", b"hello"))]
             + [{**binding, "range_id": "out-pending", "ns": 10, "status": "discarded"}],
             "acks": [{"ack_id": f"ack-{i}", "direction": direction, "ns": i + 5, "generation": 4,
                       "through_offset": size, "new_credit": size}
                      for i, (direction, size) in enumerate((("in", 3), ("out", 5)))],
             "parked": {**binding, "ns": 9, "pending_bytes": 1, "uncredited_bytes": 1},
             "drain": {**binding, "ns": 13, "holders": {"child": [], "pipes": [], "ports": [],
                                                        "pending_buffers": []}}})


def _retention():
    owners = [{"pid": 101 + i, "start_ticks": 31 + i, "role": role}
              for i, role in enumerate(c3.ROLES)]
    processes = [{**owner, "rss": 80, "pss": 60, "rss_anon": 40} for owner in owners]
    samples = []
    for cycle in range(c3.WARMUP + c3.MEASURED_CYCLES):
        begin = 2 * c3.PEAK_SAMPLE_NS * cycle
        stop = begin + c3.PEAK_SAMPLE_NS
        census = {**CLOCK, "boot_id": "fixture-boot", "complete": True}
        samples.append({"cycle": cycle, "start_ns": begin, "stop_ns": stop,
                        "samples": [{**census, "ns": ns, "processes": deepcopy(processes)}
                                    for ns in (begin, stop)],
                        "drained": {**census, "ns": stop + 1, "processes": deepcopy(processes),
                                    "retained": {"fds": [], "mappings": [], "late_processes": []}}})
    return ({"boot_id": "fixture-boot", "cohort": "connected", "owners": owners}, {"cycles": samples})


def _observer():
    scope = "fixture/xvfb/fixed-load/observer"
    arms = {"light": {"reset": "obs-a", "configuration": "minimal", "window_ns": 40 * MS},
            "detailed": {"reset": "obs-b", "configuration": "detailed", "window_ns": 40 * MS}}
    offers = [{"occurrence": f"observer-{i}", "ns": i * MS, "marker": f"expected-{i}"} for i in range(2)]
    resource = {"cpu_ns": 10, "rss_bytes": 20, "fds": 2, "output_bytes": 50}
    observations = [{**row, **CLOCK, "offered_ns": row["ns"], "acquired_ns": row["ns"] + MS,
                     "verified_ns": row["ns"] + 2 * MS} for row in offers]
    return ({"scope": scope, "arms": arms, "offers": offers},
            {name: {**arm, "scope": scope, "drain_ns": 41 * MS, "producer_count": len(offers),
                    "observations": deepcopy(observations),
                    "resources": {"product": resource.copy(), "observer": resource.copy()}}
             for name, arm in arms.items()})


FACTORIES = dict(zip(c3.CELLS, (_readiness, _readers, _wall, _retirement, _pty, _retention, _observer),
                     strict=True))


def fixture_bytes(cell, spec, evidence):
    header = {"schema": FIXTURE_SCHEMA, "origin": "fixture", "cell": cell}
    registration = canonical_bytes({**header, "registration": spec})
    parent = _sha(registration)
    capture = canonical_bytes({**header, "spec_sha256": parent, "observations": evidence})
    return registration, capture


def fixture(cell):
    spec, evidence = FACTORIES[cell]()
    return {**CLOCK, "product": "fixture-ui-product", **spec}, evidence


def replay(cell, spec, evidence):
    registration, capture = fixture_bytes(cell, spec, evidence)
    return replay_fixture(cell, registration, capture, spec_sha256=_sha(registration),
                          evidence_sha256=_sha(capture))


def _benign(cell, spec, evidence):
    if cell == READY:
        evidence["launch"]["mount_ns"] += MS
    elif cell == READERS:
        evidence["receipts"].reverse()
    elif cell == WALL:
        evidence["acks"].remove("wall-0")
    elif cell == RETIRE:
        evidence["releases"].reverse()
    elif cell == PTY:
        evidence["acks"].append({"ack_id": "stale", "direction": "out", "generation": 3,
                                 "ns": 8, "through_offset": 6, "new_credit": 0})
    elif cell == RETAIN:
        for index, cycle in enumerate(evidence["cycles"]):
            for sample in cycle["samples"]:
                sample["processes"][0]["rss_anon"] += index * c3.LEAK_PLANT_BYTES
    elif cell == OBSERVE:
        for arm in ("light", "detailed"):
            spec["arms"][arm]["configuration"] = evidence[arm]["configuration"] = "minimal"
            evidence[arm]["observations"].reverse()


@pytest.mark.parametrize("cell", c3.CELLS)
def test_healthy_and_registered_benign(cell):
    spec, evidence = fixture(cell)
    healthy = replay(cell, spec, evidence)
    _benign(cell, spec, evidence)
    benign = replay(cell, spec, evidence)
    assert healthy["status"] == benign["status"] == "QUALIFIED"
    assert healthy["issues"] == benign["issues"] == ()
    if cell == WALL:
        assert benign["metrics"]["ack_gaps"] == ("wall-0",)
        assert healthy["metrics"]["ack_gaps"] == ()
        assert benign["metrics"]["age_by_occurrence"] == healthy["metrics"]["age_by_occurrence"]
    elif cell == PTY:
        assert benign["metrics"]["stale_acks"] == 1
        assert benign["metrics"]["credited_bytes"] == healthy["metrics"]["credited_bytes"]
    elif cell == RETAIN:
        assert benign["metrics"]["peaks"]["rss_anon"]["main"] > healthy["metrics"]["peaks"]["rss_anon"]["main"]
        assert benign["metrics"]["slope"] == healthy["metrics"]["slope"]


def _reject(cell, edit, reason):
    spec, evidence = fixture(cell)
    edit(spec, evidence)
    result = replay(cell, spec, evidence)
    assert result["status"] == "REJECTED"
    assert any(row[-1] == reason for row in result["issues"])
    return result["metrics"]


@pytest.mark.parametrize("patch,reason,guard,replacement", [
    ({"generation": 1}, "wrong_viewport_or_marker_identity", ', "generation"', ""),
    ({"viewport": "guest-output"}, "wrong_viewport_or_marker_identity",
     '"viewport", "tile", "generation"', '"tile", "generation"'),
    ({"dpi": 144}, "wrong_viewport_or_marker_identity", ', "dpi", "zoom"', ', "zoom"'),
    ({"zoom": "2/1"}, "wrong_viewport_or_marker_identity", ', "dpi", "zoom"', ', "dpi"'),
    ({"transform": "rotated-90"}, "wrong_viewport_or_marker_identity",
     ', "dpi", "zoom", "transform"', ', "dpi", "zoom"'),
    ({"crop": [0, 0, 1, 1]}, "wrong_viewport_or_marker_identity", ', "crop"', ""),
    ({"acquired_ns": 300 * MS, "verified_ns": 260 * MS}, "unbound_viewport_clock",
     "not trigger <= acquired <= verified", "trigger > acquired"),
    ({"uncertainty_ns": MS + 1}, "viewport_horizon_exceeded",
     "latency + uncertainty > VIEWPORT_NS", "latency > VIEWPORT_NS"),
])
def test_readiness_wrong_marker_viewport_or_horizon(monkeypatch, patch, reason, guard, replacement):
    spec, evidence = fixture(READY)
    evidence["viewport"].update(patch)
    assert replay(READY, spec, evidence)["issues"] == (("ready", reason),)
    monkeypatch.setattr(c3, "_viewport", _weaken(c3._viewport, guard, replacement))
    assert replay(READY, spec, evidence)["status"] == "QUALIFIED"


def test_readiness_ready_delay_and_distinct_launch_ceiling():
    spec, evidence = fixture(READY)
    assert replay(READY, spec, evidence)["metrics"]["upper_ns"] == c3.VIEWPORT_NS
    spec["launch_offer_ns"] = 0
    for key in ("launch_ns", "window_show_ns", "core_ns", "adapter_ns", "preload_ns",
                "receiver_ns", "mount_ns", "renderer_ready_ns"):
        evidence["launch"][key] += c3.LAUNCH_NS
    for key in ("trigger_ns", "capture_ns"):
        spec["offer"][key] += c3.LAUNCH_NS
    evidence["action"]["trigger_ns"] += c3.LAUNCH_NS
    evidence["viewport"] = _pixel(spec["offer"])
    result = replay(READY, spec, evidence)
    assert result["issues"] == (("ready", "launch_horizon_exceeded"),)
    _reject(READY, lambda _, evidence: evidence["launch"].update(renderer_ready_ns=300 * MS),
            "renderer_ready_pending_at_trigger")


@pytest.mark.parametrize("edit,reason", [
    (lambda _, ev: ev["receipts"][3].update(rgb24_hex="000000"), "rgb24_digest_or_dimensions_mismatch"),
    (lambda _, ev: ev["receipts"].pop(), "assigned_reader_missing"),
    (lambda _, ev: ev["receipts"][-1].update(verified_ns=c3.READER_NS + 1), "reader_horizon_exceeded"),
])
def test_all_reader_endpoint_is_withheld(edit, reason):
    metrics = _reject(READERS, edit, reason)
    assert (metrics["assigned"], metrics["verified"], metrics["missing"], metrics["all_readers_ns"]) == (8, 7, 1, None)


def _stale_wall(_, evidence):
    previous, current = evidence["viewports"][:2]
    assert previous["rgb24_hex"] != current["rgb24_hex"]
    current["rgb24_hex"] = previous["rgb24_hex"]


def test_wall_stale_pixels_with_healthy_ack():
    metrics = _reject(WALL, _stale_wall, "stale_or_wrong_pixels")
    assert metrics["ack_gaps"] == ()
    assert metrics["assigned_p95"]["value_ns"] is None


def test_wall_stale_runs_are_cut_by_fold():
    spec, evidence = fixture(WALL)
    for index in (0, 1, 2):
        evidence["viewports"][index]["rgb24_hex"] = "000000"
    metrics = replay(WALL, spec, evidence)["metrics"]
    assert metrics["missed"] == 3 and metrics["missed_fraction"] == Fraction(3, 5)
    assert metrics["longest_missed_run"] == 2
    assert metrics["run_occurrences"] == (("wall-0", "wall-1"),)
    assert metrics["scheduled_hidden"] == 1


@pytest.mark.parametrize("edit,reason", [
    (lambda _, ev: ev["viewports"].pop(), "missing_viewport_witness"),
    (lambda _, ev: ev["viewports"][0].update(clock="unrelated-boot"), "unbound_viewport_witness"),
    (lambda _, ev: ev["viewports"][0].update(rgb24_hex="000000"), "stale_or_wrong_pixels"),
])
def test_wall_witness_negative_controls(edit, reason):
    _reject(WALL, edit, reason)


@pytest.mark.parametrize("cut", ["generation", "folded", "hidden"])
@pytest.mark.parametrize("reverse", [False, True])
def test_wall_witness_order_survives_episode_cut(monkeypatch, cut, reverse):
    spec, evidence = fixture(WALL)
    generation_cut = cut == "generation"
    triggers = (100, 120, 200, 300, 400, 500) if generation_cut else (10, 100, 110, 120, 200, 300)
    for index, (offer, trigger) in enumerate(zip(spec["offers"], triggers, strict=True)):
        offer.update(trigger_ns=trigger * MS, capture_ns=(trigger - 1) * MS)
        if generation_cut and index > 0:
            offer["generation"] = 3
            offer["pixel_sha256"] = _sha(_marker_pixels(offer))
    if not generation_cut:
        spec["offers"][2]["visibility"] = cut
    rows = [_pixel(offer) for offer in spec["offers"] if offer["visibility"] == "visible"]
    evidence["viewports"] = rows
    before, after = rows[:2] if generation_cut else rows[1:3]
    before.update(acquired_ns=190 * MS, verified_ns=195 * MS, uncertainty_ns=0)
    acquired = 130 if reverse else 190
    after.update(acquired_ns=acquired * MS, verified_ns=(acquired + 5) * MS, uncertainty_ns=0)
    if reverse:
        with pytest.raises(c3.C3EvidenceError, match="visible_witness_time_reversed"):
            replay(WALL, spec, evidence)
        guard = "acquired >= prior_acquired.get(tile, start.ns)"
        monkeypatch.setitem(c3._REDUCERS, WALL, _weaken(c3._wall, guard, "True"))
    result = replay(WALL, spec, evidence)
    assert result["status"] == "QUALIFIED"
    assert (before["occurrence"], after["occurrence"]) not in [
        (left, right) for left, right, _ in result["metrics"]["verified_update_gaps_ns"]
    ]


def _source_only(_, evidence):
    evidence["releases"].pop()


def test_source_retirement_cannot_retire_display():
    metrics = _reject(RETIRE, _source_only, "lease_release_unproven")
    assert metrics["source_release_ns"] == 11
    assert metrics["display_release_ns"] is metrics["retirement_ns"] is None


@pytest.mark.parametrize("edit,reason", [
    (lambda _, ev: ev["releases"][-1].update(ns=11), "closed_during_in_flight_read"),
    (lambda _, ev: ev["census"]["holders"]["fds"].append("display-fd"), "holders_or_late_census"),
    (lambda _, ev: ev["reopen"].update(generation=3), "stale_reopen"),
])
def test_retirement_negative_controls(edit, reason):
    assert _reject(RETIRE, edit, reason)["retirement_ns"] is None


def test_retirement_observes_deferred_release():
    spec, evidence = fixture(RETIRE)
    evidence["releases"][-1]["ns"] = 25
    early = replay(RETIRE, spec, evidence)
    assert early["metrics"]["retirement_ns"] is None
    evidence["census"]["ns"] = 26
    evidence["reopen"]["ns"] = 27
    assert replay(RETIRE, spec, evidence)["metrics"]["retirement_ns"] == 16


def _bad_stale_ack(spec, evidence):
    _benign(PTY, spec, evidence)
    evidence["acks"][-1]["new_credit"] = 1


def _append_detached_ack(spec, evidence, *, delay=1, through_offset=5, new_credit=0):
    evidence["acks"].append({"ack_id": "post-detach", "direction": "out", "generation": spec["generation"],
                             "ns": evidence["detach_ns"] + delay, "through_offset": through_offset,
                             "new_credit": new_credit})


@pytest.mark.parametrize("edit,reason", [
    (_bad_stale_ack, "stale_or_detached_ack_credited"),
    (lambda _, ev: ev["terminals"][1].update(target_hex="68656c6c6e"), "pty_transcript_or_target_mismatch"),
    (lambda _, ev: ev["drain"]["holders"]["child"].append("child-generation-4"), "pty_drain_unsettled"),
    (lambda spec, ev: _append_detached_ack(spec, ev, new_credit=1), "ack_credit_outside_offered_range"),
])
def test_pty_negative_controls(edit, reason):
    _reject(PTY, edit, reason)


@pytest.mark.parametrize("delay", [0, 1])
@pytest.mark.parametrize("through_offset,new_credit", [(4, 0), (6, 0), (7, 0), (7, 2)])
def test_pty_detached_ack_must_reconcile_offset(monkeypatch, delay, through_offset, new_credit):
    spec, evidence = fixture(PTY)
    _append_detached_ack(spec, evidence, delay=delay, through_offset=through_offset, new_credit=new_credit)
    result = replay(PTY, spec, evidence)
    assert result["issues"] == (("post-detach", "ack_credit_outside_offered_range"),)
    assert result["metrics"]["credited_bytes"]["out"] == 5
    guard = 'newly_credited != ack["new_credit"] or ack["through_offset"] > offsets[direction]'
    replacement = f'ack["ns"] < detach and ({guard})'
    monkeypatch.setitem(c3._REDUCERS, PTY, _weaken(c3._pty, guard, replacement))
    assert replay(PTY, spec, evidence)["issues"] != result["issues"]


@pytest.mark.parametrize("delay", [0, 1])
def test_pty_detached_ack_cannot_credit_verified_bytes(monkeypatch, delay):
    spec, evidence = fixture(PTY)
    evidence["terminals"][-1].update(
        ns=evidence["parked"]["ns"], status="verified", transcript_hex="21", target_hex="21",
        transcript_source=spec["transcript_source"], target_source=spec["target_source"],
    )
    evidence["parked"]["pending_bytes"] = 0
    _append_detached_ack(spec, evidence, delay=delay)
    result = replay(PTY, spec, evidence)
    assert result["status"] == "QUALIFIED"
    assert result["metrics"]["credited_bytes"]["out"] == 5
    evidence["acks"][-1].update(through_offset=6, new_credit=1)
    result = replay(PTY, spec, evidence)
    assert result["issues"] == (("post-detach", "stale_or_detached_ack_credited"),)
    assert result["metrics"]["credited_bytes"]["out"] == 5
    guard = 'if ack["ns"] >= detach:'
    monkeypatch.setitem(c3._REDUCERS, PTY, _weaken(c3._pty, guard, "if False:"))
    assert replay(PTY, spec, evidence)["metrics"]["credited_bytes"]["out"] == 6


def test_pty_drain_deadline_is_inclusive(monkeypatch):
    spec, evidence = fixture(PTY)
    deadline = evidence["detach_ns"] + spec["drain_ns"]
    evidence["drain"]["ns"] = deadline
    assert replay(PTY, spec, evidence)["metrics"]["retirement_ns"] == spec["drain_ns"]
    evidence["drain"]["ns"] = deadline + 1
    result = replay(PTY, spec, evidence)
    assert result["issues"] == ((spec["attachment"], "pty_drain_unsettled"),)
    assert result["metrics"]["retirement_ns"] is None
    guard = 'or drain_ns > detach + spec["drain_ns"]'
    monkeypatch.setitem(c3._REDUCERS, PTY, _weaken(c3._pty, guard, ""))
    assert replay(PTY, spec, evidence)["status"] == "QUALIFIED"


def test_pty_parked_backlog_and_unique_readback():
    metrics = replay(PTY, *fixture(PTY))["metrics"]
    assert metrics["observed_pending_high_water"] == metrics["observed_uncredited_high_water"] == 1
    assert metrics["dispositions"]["out-pending"] == "discarded"
    assert metrics["verified_bytes"] == {"in": 3, "out": 5}
    assert metrics["ack_latency_ns"] == {"ack-0": 4, "ack-1": 4}


def _leak(_, evidence):
    for index, cycle in enumerate(evidence["cycles"]):
        for metric in ("pss", "rss_anon"):
            cycle["drained"]["processes"][0][metric] += index * c3.LEAK_PLANT_BYTES


def test_retention_planted_slope_and_freed_sham():
    metrics = _reject(RETAIN, _leak, "settled_retention_detected")
    assert metrics["slope"]["pss"]["tree"] == metrics["slope"]["rss_anon"]["tree"] == c3.LEAK_PLANT_BYTES
    spec, evidence = fixture(RETAIN)
    _benign(RETAIN, spec, evidence)
    assert replay(RETAIN, spec, evidence)["metrics"]["slope"]["rss_anon"]["tree"] == 0


def test_retention_truncated_cohort_and_retained_fd():
    assert _reject(RETAIN, lambda _, ev: ev["cycles"].pop(), "truncated_retention_cohort")["slope"] is None
    metrics = _reject(RETAIN, lambda _, ev: ev["cycles"][-1]["drained"]["retained"]["fds"].append("fd-9"),
                      "retained_owners")
    assert metrics["cycles"] == 44


@pytest.mark.parametrize("cycle", [4, c3.WARMUP + 4])
def test_retention_checks_holders_before_final_cycle(monkeypatch, cycle):
    spec, evidence = fixture(RETAIN)
    evidence["cycles"][cycle]["drained"]["retained"]["fds"].append("fd-9")
    assert replay(RETAIN, spec, evidence)["issues"] == ((cycle, "retained_owners"),)
    mutant = _weaken(c3._retention, "if any(held.values()):",
                     "if index == len(cycles) - 1 and any(held.values()):")
    monkeypatch.setitem(c3._REDUCERS, RETAIN, mutant)
    assert replay(RETAIN, spec, evidence)["status"] == "QUALIFIED"


@pytest.mark.parametrize("edit,reason", [
    (lambda _, ev: ev["cycles"][-1]["samples"].pop(), "incomplete_peak_sampling"),
    (lambda _, ev: ev["cycles"][-1]["drained"]["processes"][0].update(start_ticks=40),
     "process_generation_mismatch"),
])
def test_retention_unusable_census_cannot_qualify(edit, reason):
    spec, evidence = fixture(RETAIN)
    edit(spec, evidence)
    with pytest.raises(c3.C3EvidenceError, match=reason):
        replay(RETAIN, spec, evidence)


def _shell_fixture():
    spec, _ = fixture(RETAIN)
    spec = {**spec, "cohort": "ac14-shell-rss", "configured_exit_ns": 600_000 * MS}
    peaks = {"main": 150_000_000, "renderer": 100_000_000, "tree": 400_000_000, "utility": 30_000_000}
    return spec, {"samples": [{**CLOCK, "ns": ns * MS, "rss_bytes": peaks.copy()}
                               for ns in range(0, 120_001, 5_000)]}


def test_shell_clean_and_utility_diagnostic_peak():
    spec, evidence = _shell_fixture()
    result = replay(RETAIN, spec, evidence)
    assert result["status"] == "QUALIFIED"
    assert result["metrics"]["samples"] == 25
    assert result["metrics"]["peaks"] == evidence["samples"][0]["rss_bytes"]
    evidence["samples"][4]["rss_bytes"].update(utility=260_000_001, tree=600_000_000)
    assert replay(RETAIN, spec, evidence)["status"] == "QUALIFIED"


@pytest.mark.parametrize("role,limit", [
    ("main", 200_000_000), ("renderer", 370_000_000), ("tree", 1_150_000_000),
])
def test_shell_peak_accepts_boundary_and_rejects_one_byte_over(role, limit):
    spec, evidence = _shell_fixture()
    values = evidence["samples"][-1]["rss_bytes"]
    if role == "renderer":
        values["tree"] = 600_000_000
    values[role] = limit
    assert replay(RETAIN, spec, evidence)["status"] == "QUALIFIED"
    values[role] += 1
    assert replay(RETAIN, spec, evidence)["issues"] == ((role, "shell_rss_cap_exceeded"),)


@pytest.mark.parametrize("count,reason", [(0, "empty_or_short_shell_cohort"), (24, "truncated_or_misaligned_shell_cohort")])
def test_shell_incomplete_profiles_cannot_supply_a_peak(count, reason):
    spec, evidence = _shell_fixture()
    evidence["samples"] = evidence["samples"][:count]
    result = replay(RETAIN, spec, evidence)
    assert result["issues"] == (("samples", reason),)
    assert result["metrics"]["peaks"] is result["metrics"]["slope"] is None


def _drop_collector(_, evidence):
    evidence["detailed"]["observations"].pop()


@pytest.mark.parametrize("edit", [
    _drop_collector,
    lambda _, ev: ev["detailed"]["observations"][0].update(marker="wrong-effect"),
    lambda _, ev: ev["light"]["observations"][0].update(clock="wrong-clock"),
])
def test_observer_false_comparison_blocked_despite_product_count(edit):
    metrics = _reject(OBSERVE, edit, "collector_evidence_missing_or_unbound")
    assert metrics["lost_rows"] == 1 and metrics["endpoint_delta_ns"] is None


def test_observer_detects_plant_inside_charged_endpoint():
    spec, evidence = fixture(OBSERVE)
    evidence["detailed"]["observations"][0]["verified_ns"] += 10 * MS
    result = replay(OBSERVE, spec, evidence)
    assert result["status"] == "QUALIFIED"
    assert result["metrics"]["endpoint_delta_ns"] == {"observer-0": 10 * MS, "observer-1": 0}


@pytest.mark.parametrize("test,attribute,mutant", [
    (test_wall_stale_pixels_with_healthy_ack, "_readback_bytes", lambda row, _: _marker_pixels(row)),
    (test_retention_planted_slope_and_freed_sham, "LEAK_SENSITIVITY_BYTES", 1_048_577),
])
def test_controls_kill_weakened_rules(monkeypatch, test, attribute, mutant):
    monkeypatch.setattr(c3, attribute, mutant)
    with pytest.raises(AssertionError):
        test()


def test_source_only_mutation_killed(monkeypatch):
    def credit_source_as_display(spec, evidence, digest):
        evidence = deepcopy(evidence)
        if len(evidence["releases"]) == 1:
            source = evidence["releases"][0]
            evidence["releases"].append({**source, "kind": "display", "reason": "display_retired",
                                         "lease": spec["leases"]["display"], "ns": evidence["read_complete"]["ns"]})
        return c3._retirement(spec, evidence, digest)

    monkeypatch.setitem(c3._REDUCERS, RETIRE, credit_source_as_display)
    with pytest.raises(AssertionError):
        test_source_retirement_cannot_retire_display()


def _unbound_viewport_clock(_, evidence):
    row = evidence["viewport"]
    row["acquired_ns"] = row["trigger_ns"]


def _wrong_action(_, evidence):
    evidence["action"]["action"] = "other-action"


def _foreign_reader(_, evidence):
    evidence["receipts"][0]["verifier"] = "other-verifier"


def _busy_reader_queue(_, evidence):
    evidence["queue"]["remaining"] = 1


def _late_display_release(spec, evidence):
    late = spec["command_ns"] + c3.STOP_NS + 1
    evidence["releases"][-1]["ns"] = evidence["census"]["ns"] = late
    evidence["reopen"]["ns"] = late + 1


def _wrong_pty_digest(_, evidence):
    evidence["terminals"][1].update(transcript_hex="68656c6c6e", target_hex="68656c6c6e")


def _wrong_ack_credit(_, evidence):
    evidence["acks"][1]["new_credit"] = 4


def _early_pty_ack(_, evidence):
    evidence["acks"][0]["ns"] = 0


def _credit_discarded_range(_, evidence):
    evidence["acks"][1].update(through_offset=6, new_credit=6, ns=9)


def _parked_watermark(field):
    def edit(_, evidence):
        evidence["parked"][field] = 999

    return edit


@pytest.mark.parametrize("cell,edit,reason", [
    (READY, _unbound_viewport_clock, "unbound_viewport_clock"),
    (READY, lambda _, ev: ev["viewport"].update(acquired_ns=249 * MS), "unbound_viewport_clock"),
    (READY, _wrong_action, "action_unverified"),
    (READY, lambda _, ev: ev.pop("action"), "action_unverified"),
    (READERS, _foreign_reader, "reader_identity_mismatch"),
    (READERS, _busy_reader_queue, "reader_queue_not_drained_or_over_capacity"),
    (READERS, lambda _, ev: ev["queue"].update(peak=9), "reader_queue_not_drained_or_over_capacity"),
    (RETIRE, _late_display_release, "lease_release_unproven"),
    (PTY, _wrong_pty_digest, "pty_transcript_or_target_mismatch"),
    (PTY, _wrong_ack_credit, "ack_credit_outside_offered_range"),
    (PTY, _early_pty_ack, "ack_precedes_offered_bytes"),
    (PTY, lambda _, ev: ev["acks"][1].update(through_offset=7, new_credit=7),
     "ack_credit_outside_offered_range"),
    (PTY, _credit_discarded_range, "ack_credits_unverified_bytes"),
    (PTY, _parked_watermark("pending_bytes"), "parked_pty_watermark_mismatch"),
    (PTY, _parked_watermark("uncredited_bytes"), "parked_pty_watermark_mismatch"),
])
def test_review_faults(cell, edit, reason):
    _reject(cell, edit, reason)


def test_non_stop_retirement_uses_registered_deadline():
    spec, evidence = fixture(RETIRE)
    spec.update(command="hide", drain_ns=5)
    assert replay(RETIRE, spec, evidence)["status"] == "QUALIFIED"
    spec["drain_ns"] = 4
    result = replay(RETIRE, spec, evidence)
    assert result["status"] == "REJECTED"
    assert ("pending-frame", "holders_or_late_census") in result["issues"]


def test_pty_cannot_qualify_an_empty_or_fully_discarded_roster():
    spec, evidence = fixture(PTY)
    for terminal in evidence["terminals"]:
        terminal.update(status="discarded", ns=evidence["detach_ns"])
    evidence["acks"].clear()
    evidence["parked"].update(pending_bytes=9, uncredited_bytes=9)
    result = replay(PTY, spec, evidence)
    assert result["status"] == "REJECTED"
    assert result["issues"] == (("pty-attach", "no_verified_pty_bytes"),)
    assert result["metrics"]["verified_bytes"] == {"in": 0, "out": 0}
    spec["ranges"].clear()
    evidence["terminals"].clear()
    with pytest.raises(c3.C3EvidenceError, match="empty_byte_roster"):
        replay(PTY, spec, evidence)


def test_pty_parked_counts_use_the_census_tick():
    spec, evidence = fixture(PTY)
    evidence["parked"].update(ns=5, pending_bytes=0, uncredited_bytes=5)
    result = replay(PTY, spec, evidence)
    assert result["status"] == "QUALIFIED"
    assert result["metrics"]["credited_bytes"] == {"in": 3, "out": 5}
    assert result["metrics"]["observed_uncredited_high_water"] == 5


def test_pty_ack_order_is_per_direction():
    spec, evidence = fixture(PTY)
    evidence["acks"].reverse()
    assert replay(PTY, spec, evidence)["metrics"]["credited_bytes"] == {"in": 3, "out": 5}
    evidence["acks"].append({**evidence["acks"][0], "ack_id": "out-early", "ns": 5, "new_credit": 0})
    with pytest.raises(c3.C3EvidenceError, match="invalid_ack"):
        replay(PTY, spec, evidence)


def test_pty_offers_cannot_regress_within_a_direction():
    spec, evidence = fixture(PTY)
    spec["ranges"][1]["offered_ns"], spec["ranges"][2]["offered_ns"] = 8, 2
    evidence["terminals"][1]["ns"] = 8
    evidence["acks"][1]["ns"] = 9
    with pytest.raises(c3.C3EvidenceError, match="invalid_ordered_byte_roster"):
        replay(PTY, spec, evidence)


@pytest.mark.parametrize("second_trigger,second_capture", [(180, 150), (180, 200), (210, 150)])
def test_wall_registered_ticks_cannot_regress(second_trigger, second_capture):
    spec, evidence = fixture(WALL)
    for i, times in enumerate(((200, 199, 250, 260), (second_trigger, second_capture, 255, 265))):
        trigger, capture, acquired, verified = (tick * MS for tick in times)
        spec["offers"][i].update(trigger_ns=trigger, capture_ns=capture)
        evidence["viewports"][i].update(acquired_ns=acquired, verified_ns=verified)
    with pytest.raises(c3.C3EvidenceError, match="wall_offer_time_reversed_or_invalid"):
        replay(WALL, spec, evidence)


def test_wall_passes_registered_and_verified_ticks_to_tail(monkeypatch):
    reduce_tail = c3.reduce_tail

    def check_ticks(design, events):
        for event in events:
            assert event.start.clock == event.end.clock == CLOCK["clock"]
            assert event.end.ns - event.start.ns == (0 if event.missed_visible else 99 * MS)
        return reduce_tail(design, events)

    monkeypatch.setattr(c3, "reduce_tail", check_ticks)
    assert replay(WALL, *fixture(WALL))["status"] == "QUALIFIED"
    test_wall_stale_pixels_with_healthy_ack()


def _unequal_observer_windows(spec, evidence):
    spec["arms"]["detailed"]["window_ns"] = 80 * MS
    evidence["detailed"].update(window_ns=80 * MS, drain_ns=81 * MS)


def _late_observer_offer(spec, evidence):
    tick = spec["arms"]["light"]["window_ns"] + 1
    spec["offers"][1]["ns"] = tick
    for arm in ("light", "detailed"):
        evidence[arm]["observations"][1].update(offered_ns=tick, acquired_ns=tick, verified_ns=tick)


def _boolean_observer_offer(spec, evidence):
    spec["offers"][1]["ns"] = True
    for arm in ("light", "detailed"):
        evidence[arm]["observations"][1]["offered_ns"] = 1


def _boolean_ready_generation(spec, evidence):
    spec["offer"]["generation"] = 1
    spec["offer"]["pixel_sha256"] = _sha(_marker_pixels(spec["offer"]))
    evidence["viewport"] = _pixel(spec["offer"])
    evidence["action"]["generation"] = True


def _boolean_reader_generation(spec, evidence):
    spec["readers"][0]["generation"] = 1
    evidence["receipts"][0]["generation"] = True


@pytest.mark.parametrize("cell,edit,reason", [
    (READY, _boolean_ready_generation, "action_unverified"),
    (READERS, _boolean_reader_generation, "reader_identity_mismatch"),
    (READERS, lambda _, ev: ev["receipts"][0].update(dimensions=[True, True]), "reader_identity_mismatch"),
])
def test_evidence_matches_registered_types(cell, edit, reason):
    _reject(cell, edit, reason)


def _boolean_retirement_generation(spec, evidence):
    spec["generation"] = False
    for row in (evidence["pending"], evidence["census"], evidence["read_complete"], *evidence["releases"]):
        row["generation"] = 0
    evidence["reopen"]["generation"] = 1


def _boolean_retirement_drain(spec, evidence):
    spec.update(command="hide", drain_ns=True)
    for row in (evidence["census"], evidence["reopen"], evidence["read_complete"], *evidence["releases"]):
        row["ns"] = 11


def _empty_boot_identity(spec, evidence):
    spec["boot_id"] = ""
    for cycle in evidence["cycles"]:
        for row in (*cycle["samples"], cycle["drained"]):
            row["boot_id"] = ""


@pytest.mark.parametrize("cell,edit,reason", [
    (READY, lambda spec, ev: (spec["offer"].update(action=None), ev["action"].update(action=None)),
     "invalid_readiness_registration"),
    (READY, lambda spec, ev: (spec.update(launcher=""), ev["launch"].update(launcher="")),
     "invalid_readiness_registration"),
    (READERS, lambda spec, ev: (spec["readers"][0].update(verifier=""),
                              ev["receipts"][0].update(verifier="")), "invalid_reader_registration"),
    (RETIRE, _boolean_retirement_generation, "invalid_retirement_registration"),
    (RETIRE, _boolean_retirement_drain, "invalid_retirement_clock"),
    (RETIRE, lambda spec, _: spec["leases"].update(source="", display=" "), "invalid_registered_leases"),
    (PTY, lambda spec, _: spec.update(attachment=""), "invalid_pty_registration"),
    (RETAIN, _empty_boot_identity, "incomplete_process_census"),
    (OBSERVE, lambda spec, _: spec["arms"].update(extra={}), "invalid_observer_registration"),
    (OBSERVE, lambda spec, _: spec["arms"].pop("light"), "invalid_observer_registration"),
    (OBSERVE, _unequal_observer_windows, "unmatched_observer_windows"),
    (OBSERVE, _late_observer_offer, "invalid_observer_offer"),
    (OBSERVE, _boolean_observer_offer, "invalid_observer_offer"),
    (OBSERVE, lambda spec, ev: (spec.update(scope=""), ev["light"].update(scope=""),
                               ev["detailed"].update(scope="")), "invalid_observer_registration"),
    (OBSERVE, lambda spec, ev: (spec["arms"]["light"].update(reset=""), ev["light"].update(reset="")),
     "unmatched_observer_arm"),
    (OBSERVE, lambda spec, ev: (spec["arms"]["light"].update(configuration=""),
                               ev["light"].update(configuration="")), "unmatched_observer_arm"),
    (OBSERVE, lambda spec, ev: (spec["offers"][0].update(marker=""), ev["light"]["observations"][0].update(marker=""),
                               ev["detailed"]["observations"][0].update(marker="")), "invalid_observer_offer"),
])
def test_invalid_registrations_raise(cell, edit, reason):
    spec, evidence = fixture(cell)
    edit(spec, evidence)
    with pytest.raises(c3.C3EvidenceError, match=reason):
        replay(cell, spec, evidence)


def _weaken(function, old, new):
    source = getsource(function)
    assert source.count(old) == 1
    namespace = {}
    exec(compile(source.replace(old, new), "<C3 mutant>", "exec"), function.__globals__, namespace)
    return namespace[function.__name__]


@pytest.mark.parametrize("cell,function,old,new,control,reason", [
    (READY, "_viewport", "or acquired - uncertainty < max(trigger, capture)", "",
     _unbound_viewport_clock, "unbound_viewport_clock"),
    (READY, "_readiness", "if (action is None or", "if False and (action is None or",
     _wrong_action, "action_unverified"),
    (READERS, "_readers", "if (not _bound(spec, row)", "if False and (not _bound(spec, row)",
     _foreign_reader, "reader_identity_mismatch"),
    (READERS, "_readers", 'if queue["peak"] > spec["queue_capacity"] or queue["remaining"] or any(holders.values()):',
     "if False:", _busy_reader_queue, "reader_queue_not_drained_or_over_capacity"),
    (RETIRE, "_retirement", 'STOP_NS if spec["command"] == "stop" else spec["drain_ns"]', "10**18",
     _late_display_release, "lease_release_unproven"),
    (PTY, "_pty", 'or _digest(transcript) != row["sha256"]', "",
     _wrong_pty_digest, "pty_transcript_or_target_mismatch"),
    (PTY, "_pty", 'if newly_credited != ack["new_credit"] or ack["through_offset"] > offsets[direction]:',
     "if False:", _wrong_ack_credit, "ack_credit_outside_offered_range"),
    (PTY, "_pty", 'if ack["ns"] < latest_offer:', "if False:",
     _early_pty_ack, "ack_precedes_offered_bytes"),
    (PTY, "_pty", 'if any(dispositions[row["range_id"]] != "verified" for row in crossed):',
     "if False:", _credit_discarded_range, "ack_credits_unverified_bytes"),
    (PTY, "_pty", 'if (parked["pending_bytes"], parked["uncredited_bytes"]) != (pending_at_park, uncredited_at_park):',
     "if False:", _parked_watermark("uncredited_bytes"), "parked_pty_watermark_mismatch"),
])
def test_review_controls_kill_reducer_mutants(monkeypatch, cell, function, old, new, control, reason):
    mutant = _weaken(getattr(c3, function), old, new)
    if function == "_viewport":
        monkeypatch.setattr(c3, function, mutant)
    else:
        monkeypatch.setitem(c3._REDUCERS, cell, mutant)
    with pytest.raises(AssertionError):
        _reject(cell, control, reason)


def test_observer_window_control_kills_mutant(monkeypatch):
    mutant = _weaken(c3._observer, 'and _matches(arms["light"], arms["detailed"], "window_ns")', "")
    monkeypatch.setitem(c3._REDUCERS, OBSERVE, mutant)
    with pytest.raises(pytest.fail.Exception, match="DID NOT RAISE"):
        test_invalid_registrations_raise(OBSERVE, _unequal_observer_windows, "unmatched_observer_windows")


def test_wall_capture_order_control_kills_mutant(monkeypatch):
    mutant = _weaken(c3._wall, "_integer(capture, previous_capture)", "_integer(capture)")
    monkeypatch.setitem(c3._REDUCERS, WALL, mutant)
    with pytest.raises(pytest.fail.Exception, match="DID NOT RAISE"):
        test_wall_registered_ticks_cannot_regress(210, 150)


@pytest.mark.parametrize("prefix", ["discarded", "unresolved", "reversed", "equal", "ordered"])
def test_pty_verified_prefix_and_time_order(prefix):
    spec, evidence = fixture(PTY)
    first, second = evidence["terminals"][1:]
    second.update(status="verified", ns=9, transcript_hex="21", target_hex="21",
                  transcript_source=spec["transcript_source"], target_source=spec["target_source"])
    evidence["acks"] = evidence["acks"][:1]
    evidence["parked"].update(pending_bytes=0, uncredited_bytes=6)
    if prefix in ("discarded", "unresolved"):
        first.update(status="discarded", ns=10)
        if prefix == "unresolved":
            evidence["terminals"].remove(first)
        evidence["parked"]["pending_bytes"] = 5
    elif prefix == "reversed":
        first["ns"], second["ns"] = 9, 8
    elif prefix == "equal":
        first["ns"] = second["ns"]
    result = replay(PTY, spec, evidence)
    if prefix in ("equal", "ordered"):
        assert result["status"] == "QUALIFIED"
        assert result["metrics"]["verified_bytes"] == {"in": 3, "out": 6}
    else:
        reason = "pty_verified_time_reversed" if prefix == "reversed" else "noncontiguous_pty_delivery"
        assert result["status"] == "REJECTED"
        assert ("out-pending", reason) in result["issues"]
        assert result["metrics"]["verified_bytes"] == {"in": 3, "out": 5 if prefix == "reversed" else 0}
        assert result["metrics"]["dispositions"]["out-pending"] == "unresolved"


@pytest.mark.parametrize("first_trigger", [99, 100, 101])
def test_wall_trigger_order_across_generations(first_trigger):
    spec, evidence = fixture(WALL)
    for index, (offer, trigger) in enumerate(zip(spec["offers"], (first_trigger, 100, 200, 300, 400, 450),
                                                strict=True)):
        offer.update(generation=2 if index == 0 else 3, trigger_ns=trigger * MS, capture_ns=trigger * MS - MS)
        offer["pixel_sha256"] = _sha(_marker_pixels(offer))
    evidence["viewports"] = [_pixel(offer) for offer in spec["offers"] if offer["visibility"] == "visible"]
    # Keep acquisition order valid so the control isolates a reversed trigger.
    evidence["viewports"][1]["acquired_ns"] += MS
    if first_trigger > 100:
        with pytest.raises(c3.C3EvidenceError, match="wall_offer_time_reversed_or_invalid"):
            replay(WALL, spec, evidence)
    else:
        assert replay(WALL, spec, evidence)["status"] == "QUALIFIED"


@pytest.mark.parametrize("window", [39 * MS, 80 * MS, None])
def test_observer_rejects_unregistered_capture_window(window):
    spec, evidence = fixture(OBSERVE)
    if window is None:
        del evidence["detailed"]["window_ns"]
    else:
        evidence["detailed"].update(window_ns=window, drain_ns=max(window, 40 * MS) + MS)
    with pytest.raises(c3.C3EvidenceError, match="unmatched_observer_arm"):
        replay(OBSERVE, spec, evidence)


def _boolean_crop(_, evidence):
    evidence["viewport"]["crop"] = [3, 5, True, True]


def test_viewport_rejects_boolean_crop_components():
    _reject(READY, _boolean_crop, "wrong_viewport_or_marker_identity")


def test_viewport_requires_list_crop_registration():
    spec, evidence = fixture(READY)
    spec["offer"]["crop"] = tuple(spec["offer"]["crop"])
    evidence["viewport"]["crop"] = spec["offer"]["crop"]
    _, capture = fixture_bytes(READY, spec, evidence)
    with pytest.raises(c3.C3EvidenceError, match="invalid_viewport_crop"):
        c3.reduce_fixture(READY, spec, evidence, evidence_sha256=_sha(capture))


@pytest.mark.parametrize("field,value,guard", [
    ("reader", "product-reader", 'or row.get("reader") != "srf-fbread"'),
    ("format", "PNG", 'or row.get("format") != "XWD"'),
    ("backend", "Wayland", 'or row.get("backend") not in ("X11", "Xvfb")'),
    ("backend", "X11", 'or row["backend"] != spec["backend"]'),
    ("visible", False, 'or row.get("visible") is not True'),
])
def test_viewport_witness_requires_reader_format_backend_and_visibility(monkeypatch, field, value, guard):
    def control(spec, evidence):
        if value == "Wayland":
            spec["backend"] = value
        evidence["viewport"][field] = value

    _reject(READY, control, "unbound_viewport_witness")
    monkeypatch.setattr(c3, "_viewport", _weaken(c3._viewport, guard, ""))
    with pytest.raises(AssertionError):
        _reject(READY, control, "unbound_viewport_witness")


_PTY_WITNESS_GUARD = 'and len({spec["product"], spec["transcript_source"], spec["target_source"]}) == 3'


@pytest.mark.parametrize("cell,registered,source,reason,guard,replacement", [
    (READY, "product", "witness", "non_independent_or_unbound_witness",
     'and spec["product"] != spec["witness"]', ""),
    (READY, "launcher", "product", "unbound_launch", '!= spec["product"]', ""),
    (PTY, "transcript_source", "product", "pty_witnesses_not_independent", _PTY_WITNESS_GUARD, ""),
    (PTY, "target_source", "transcript_source", "pty_witnesses_not_independent", _PTY_WITNESS_GUARD, ""),
    (PTY, "target_source", "product", "pty_witnesses_not_independent", _PTY_WITNESS_GUARD,
     'and spec["transcript_source"] != spec["product"] and spec["target_source"] != spec["transcript_source"]'),
])
def test_witness_independence_guards(monkeypatch, cell, registered, source, reason, guard, replacement):
    spec, evidence = fixture(cell)
    spec[registered] = spec[source]
    if registered == "launcher":
        evidence["launch"][registered] = spec[registered]
    elif cell == PTY:
        for terminal in evidence["terminals"][:2]:
            terminal[registered] = spec[registered]
    with pytest.raises(c3.C3EvidenceError, match=reason):
        replay(cell, spec, evidence)
    if registered == "launcher":
        monkeypatch.setitem(c3._REDUCERS, cell, _weaken(c3._readiness, guard, replacement))
    else:
        monkeypatch.setattr(c3_ui_adapters, "reduce_fixture", _weaken(c3.reduce_fixture, guard, replacement))
    assert replay(cell, spec, evidence)["status"] == "QUALIFIED"


def _product_reader(spec, evidence):
    spec["readers"][0]["verifier"] = evidence["receipts"][0]["verifier"] = spec["product"]


def _wrong_release_reason(_, evidence):
    evidence["releases"][1]["reason"] = c3.SOURCE_RETIRED_REASON


def _late_old_output(_, evidence):
    evidence["reopen"]["late_old_output"] = True


def _shared_retirement_lease(spec, evidence):
    source = spec["leases"]["source"]
    spec["leases"] = evidence["pending"]["leases"] = {"source": source, "display": source}
    evidence["releases"][1]["lease"] = source


def _shared_observer_reset(spec, evidence):
    spec["arms"]["detailed"]["reset"] = evidence["detailed"]["reset"] = spec["arms"]["light"]["reset"]


@pytest.mark.parametrize("cell,edit,reason,guard,replacement", [
    (RETIRE, _shared_retirement_lease, "invalid_registered_leases", "and len(set(leases.values())) == 2", ""),
    (RETIRE, lambda _, ev: ev["pending"].update(leases={"source": "src-3", "display": "other-display"}),
     "in_flight_frame_unproven", 'pending["leases"] == leases and ', ""),
    (RETIRE, lambda _, ev: ev["pending"].update(phase="different-phase"),
     "in_flight_frame_unproven", 'pending["phase"] == spec["pending_phase"]', "True"),
    (READY, lambda _, ev: ev["launch"].update(clock="wrong-clock"), "unbound_launch",
     "_bound(spec, launch) and ", ""),
    (READY, lambda _, ev: ev["launch"].update(witness="wrong-witness"), "unbound_launch",
     "_bound(spec, launch) and ", ""),
    (READY, lambda _, ev: ev["launch"].update(occurrence="other-launch"), "unbound_launch",
     'and launch["occurrence"] == offer["occurrence"]', ""),
    (READY, lambda _, ev: ev["launch"].update(launcher="other-launcher"), "unbound_launch",
     'launch["launcher"] == spec["launcher"]', 'spec["launcher"]'),
    (READY, lambda spec, _: spec.update(launch_offer_ns=2 * MS), "invalid_launch_clock",
     "_integer(launched, start)", "_integer(launched)"),
    (READY, lambda _, ev: ev["launch"].update(mount_ns=121 * MS), "invalid_readiness_milestones",
     "and tick <= ready", ""),
    (OBSERVE, lambda _, ev: ev["detailed"].update(drain_ns=39 * MS), "incomplete_observer_window",
     "_integer(end, duration)", "_integer(end)"),
    (OBSERVE, lambda spec, ev: ev["detailed"].update(producer_count=len(spec["offers"]) + 1),
     "producer_roster_mismatch", 'and observed["producer_count"] == len(roster)', ""),
    (OBSERVE, lambda _, ev: ev["detailed"]["resources"].pop("observer"),
     "incomplete_observer_resource_census", 'resource.keys() == {"product", "observer"} and ', ""),
    (OBSERVE, lambda _, ev: ev["detailed"]["resources"]["observer"].pop("fds"),
     "incomplete_observer_resource_census", 'values.keys() == {"cpu_ns", "rss_bytes", "fds", "output_bytes"}',
     "True"),
    (OBSERVE, lambda _, ev: ev["detailed"]["resources"]["observer"].update(fds=-1),
     "incomplete_observer_resource_census", "and all(_integer(value) for value in values.values())", ""),
    (OBSERVE, _shared_observer_reset, "shared_observer_reset",
     'arms["light"]["reset"] != arms["detailed"]["reset"]', "True"),
])
def test_structural_review_guards(monkeypatch, cell, edit, reason, guard, replacement):
    spec, evidence = fixture(cell)
    edit(spec, evidence)
    with pytest.raises(c3.C3EvidenceError, match=reason):
        replay(cell, spec, evidence)
    monkeypatch.setitem(c3._REDUCERS, cell, _weaken(c3._REDUCERS[cell], guard, replacement))
    assert replay(cell, spec, evidence)["status"] == "QUALIFIED"


@pytest.mark.parametrize("cell,function,guard,control,reason", [
    (READERS, "_readers", 'or assigned["verifier"] == spec["product"]',
     _product_reader, "reader_identity_mismatch"),
    (RETIRE, "_retirement", 'or row["reason"] != (SOURCE_RETIRED_REASON if kind == "source" else "display_retired")',
     _wrong_release_reason, "lease_release_unproven"),
    (RETIRE, "_retirement", 'or row["lease"] != lease',
     lambda spec, ev: ev["releases"][1].update(lease=spec["leases"]["source"]), "lease_release_unproven"),
    (RETIRE, "_retirement", 'or reopen.get("late_old_output") is not False', _late_old_output, "stale_reopen"),
])
def test_reader_and_retirement_guards(monkeypatch, cell, function, guard, control, reason):
    _reject(cell, control, reason)
    test_review_controls_kill_reducer_mutants(monkeypatch, cell, function, guard, "", control, reason)


@pytest.mark.parametrize("guard,prefix", [
    ("offset != verified[direction]", "discarded"),
    ('terminal["ns"] < prior_verified_ns[direction]', "reversed"),
])
def test_pty_prefix_controls_kill_mutants(monkeypatch, guard, prefix):
    monkeypatch.setitem(c3._REDUCERS, PTY, _weaken(c3._pty, guard, "False"))
    with pytest.raises(AssertionError, match="QUALIFIED"):
        test_pty_verified_prefix_and_time_order(prefix)


@pytest.mark.parametrize("cell,function,guard,replacement,control,args", [
    (WALL, "_wall", "prior_triggers.get(tile, start.ns)", "start.ns",
     test_wall_trigger_order_across_generations, (101,)),
    (OBSERVE, "_observer", '"reset", "configuration", "window_ns"', '"reset", "configuration"',
     test_observer_rejects_unregistered_capture_window, (80 * MS,)),
    (None, "_viewport", "type(crop) is list and ", "",
     test_viewport_requires_list_crop_registration, ()),
])
def test_registration_controls_kill_mutants(monkeypatch, cell, function, guard, replacement, control, args):
    mutant = _weaken(getattr(c3, function), guard, replacement)
    if cell is None:
        monkeypatch.setattr(c3, function, mutant)
    else:
        monkeypatch.setitem(c3._REDUCERS, cell, mutant)
    with pytest.raises(pytest.fail.Exception, match="DID NOT RAISE"):
        control(*args)


def test_nested_crop_type_control_kills_mutant(monkeypatch):
    guard = "canonical_bytes(observed[key]) == canonical_bytes(expected[key])"
    monkeypatch.setattr(c3, "_matches", _weaken(c3._matches, guard, "observed[key] == expected[key]"))
    with pytest.raises(AssertionError, match="QUALIFIED"):
        test_viewport_rejects_boolean_crop_components()
