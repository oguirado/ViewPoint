from collections import Counter
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
import random
import subprocess

import pytest

from engine.custody import capture
from engine.custody.archive import Archive, ArchiveError, ExportPolicy
from engine.integration.test_integrated_engine import go_capture, native_cuts
from engine.trials import pairs


WORKLOAD, ENVIRONMENT, ORACLE, STOP, BINDING, OUTPUT = (c * 64 for c in "abcdef")
SOURCE = pairs.Source("1" * 64, "2" * 64, 1)


def design(**changes):
    return replace(pairs.Design(
        question="Q-TORO-3", path="observation", cell="ordinary",
        candidate_profile="boundary", mode="decision",
        workload_sha256=WORKLOAD, environment_sha256=ENVIRONMENT,
        oracle_sha256=ORACLE, stop_policy_sha256=STOP,
        witness_id="outer", collector_id="capture", horizon_ns=2000,
        arrival_tolerance_ns=0, min_worthwhile_ns=500, max_tail_harm_ns=1000,
        max_relative_ci_width_pct=500, seed=36, resamples=240,
    ), **changes)


def inputs(conf, *, count=10, latency=None, full_extra_ns=0, sessions="decision",
           strata=("load",), block_prefix="block", offsets=(0, 1000)):
    blocks = [
        pairs.Block(f"{block_prefix}{i:02d}", f"{sessions}{i:02d}", strata[i % len(strata)], offsets)
        for i in range(count)
    ]
    preregistration = pairs.preregister(conf, blocks)
    assignments = pairs.assign(preregistration)
    evidence = {"arrivals": [], "finishes": [], "windows": [], "drains": []}
    for block in assignments.record()["blocks"]:
        for i, arm in enumerate(block["order"]):
            opened = i * 30000
            work_end = opened + 10000
            closed = work_end + 1000 + (full_extra_ns if arm == "B" else 0)

            def tick(ns):
                return pairs.Tick(block["session_id"], ns)

            evidence["windows"].append(pairs.Window(
                block["block_id"], arm, block["session_id"], "outer",
                tick(opened), tick(work_end), tick(closed), SOURCE,
                process_cpu_ns=60, collector_cpu_ns=50 if arm == "B" else None,
                written_bytes=100 if arm == "B" else None,
            ))
            profile = conf.reference_profile if arm == "A" else conf.candidate_profile
            active = profile in pairs.ACTIVE_PROFILES
            counter = len(offsets) if active else 0
            dispositions = {"off": "ABSENT", "disabled": "NO_SAMPLED_RECORDS"}
            evidence["drains"].append(pairs.Drain(
                block["block_id"], arm, "outer" if profile == "off" else "capture",
                profile, tick(closed), SOURCE, offered=counter, unsampled=0,
                sampled=counter, emitted=counter, drained=counter, dropped=0,
                disposition="COMPLETE" if active else dispositions[profile],
            ))
            for item in block["attempts"]:
                if item["arm"] != arm:
                    continue
                enqueue = opened + item["offset_ns"]
                ns = latency(block["block_id"], arm, item["slot"]) if latency else 100
                evidence["arrivals"].append(pairs.Arrival(item["attempt_id"], "outer", tick(enqueue), SOURCE))
                evidence["finishes"].append(pairs.Finish(
                    item["attempt_id"], "outer", tick(enqueue), tick(enqueue + ns),
                    "completed", SOURCE, OUTPUT, ORACLE, True,
                ))
    return preregistration, assignments, evidence


def trial(conf, origin="fixture", **changes):
    preregistration, assignments, evidence = inputs(conf, **changes)
    return preregistration, assignments, pairs.seal_evidence(assignments, **evidence, origin=origin)


def reduce_rows(preregistration, assignments, rows):
    sealed = pairs.seal_evidence(assignments, **rows, origin="fixture")
    return pairs.summarize(preregistration, assignments, sealed).record()


def test_v5_latency_starts_at_scheduled_offer_and_keeps_inclusive_deadline():
    conf = design(arrival_tolerance_ns=50, min_worthwhile_ns=0)
    registration, assignments, rows = inputs(conf)
    for i, arrival in enumerate(rows["arrivals"]):
        start = replace(arrival.offered, ns=arrival.offered.ns + 10)
        end = replace(arrival.offered, ns=arrival.offered.ns + (2001 if i == 0 else 2000))
        rows["arrivals"][i] = replace(arrival, offered=start)
        rows["finishes"][i] = replace(rows["finishes"][i], started=start, finished=end)
    evidence = pairs.seal_evidence(assignments, **rows, origin="fixture")
    report = pairs.summarize(registration, assignments, evidence, floor_only=True).record()
    attempts = [row for block in report["blocks"] for arm in block["arms"] for row in arm["attempts"]]
    assert sum(row["reason"] == "past_horizon" for row in attempts) == 1
    assert {row["latency_ns"] for row in attempts if row["disposition"] == "verified"} == {2000}
    assert not report["tail_supports_worthwhile_gain"]


def test_v5_assigned_p95_and_differential_loss_use_full_roster():
    conf = design(mode="pilot", min_worthwhile_ns=0, min_coverage=.8)
    registration, assignments, rows = inputs(conf, offsets=(0,) * 100)
    rows["finishes"] = [
        replace(row, finished=replace(row.finished, ns=row.finished.ns + conf.horizon_ns))
        if row.attempt_id.endswith(tuple(f":B:{i}" for i in range(90, 100))) else row
        for row in rows["finishes"]
    ]
    evidence = pairs.seal_evidence(assignments, **rows, origin="fixture")
    report = pairs.summarize(registration, assignments, evidence, floor_only=True).record()
    assert report["blocks"][0]["assigned_ranks"]["p95"][1] == {
        "rank": 95, "assigned": 100, "timely": 90, "value_ns": None,
        "occurrence_id": None, "reason": "rank_in_unobserved_tail",
    }
    assert report["point"]["candidate_p95_ns"] is None


def test_v5_tail_effect_weights_blocks_equally():
    conf = design()
    values = ((80, 92), (200, 169), (100, 69), (300, 290))
    _, assignments, rows = inputs(conf, count=len(values), offsets=(0,), latency=lambda block, arm, _:
                                  values[int(block[-2:])]["AB".index(arm)])
    decoded = {kind: {getattr(row, "attempt_id", (getattr(row, "block_id", None), getattr(row, "arm", None))): row
                      for row in group} for kind, group in rows.items()}
    blocks = [pairs._reconcile(row, *decoded.values(), conf, floor_only=True)
              for row in assignments.record()["blocks"]]
    for arm in blocks[0]["arms"]:
        original, = arm["attempts"]
        arm["attempts"] += [{**original, "attempt_id": f"{original['attempt_id']}-{i}"} for i in range(20)]
    stats = [pairs._block_stats(row, floor_only=True) for row in blocks]
    assert pairs._tail_estimate(stats, floor_only=True)["tail_delta_ns"] == Fraction(-41, 2)


# REWRITTEN from the w5 fix5 result and the recovered w7 native replay contrasts.
@pytest.mark.parametrize("forgery, issue", [
    pytest.param("drain", "capture_drain_disposition_disagrees", id="forged-drain"),
    pytest.param("header", "capture_row_shape", id="forged-header"),
])
def test_audit_reconciles_closed_native_replay_disposition(tmp_path, go_capture, forgery, issue):
    from engine.report.test_decision import QUESTION, SCOPE, Store

    store = Store(tmp_path)
    emit = native_cuts(go_capture)

    def forge_drain(rows):
        index = next(i for i, drain in enumerate(rows["drains"]) if drain.arm == "B")
        rows["drains"][index] = replace(rows["drains"][index], disposition="OVERFLOW")

    def fixture(store, name, rows):
        bindings = emit(store, name, rows)
        arm = next(key for key in bindings if key[1] == "B")
        binding = bindings[arm]
        readers = {"collector": "capture", "witness": "outer"}
        assert capture.read_replay(store.archive, binding, **readers)["disposition"] == "COMPLETE"
        if forgery == "header":
            source = f"{name}-forged-header"
            path = store.root / f"{source}.jsonl"
            original = store.policies[binding.capture_source].path
            header, *records = original.read_bytes().splitlines(keepends=True)
            forged = {**json.loads(header), "disposition": "OVERFLOW"}
            path.write_bytes(json.dumps(forged).encode() + b"\n" + b"".join(records))
            fields = {**capture.SCHEMAS[capture.CUT_SCHEMA][0], "disposition": str}
            store.policies[source] = ExportPolicy(path, "capture", capture.CUT_SCHEMA, fields, ("row_key",))
            cut = store.archive.publish_cut(source, binding.generation)
            assert cut["manifest"]["status"] == "CLOSED"
            bindings[arm] = replace(binding, capture_cut=cut["cut_id"], capture_source=source)
            with pytest.raises(ArchiveError, match="^capture_row_shape$"):
                capture.read_replay(store.archive, bindings[arm], **readers)
        return bindings

    trial = store.trial(capture_fixture=fixture, adjust_rows=forge_drain if forgery == "drain" else None)
    report = store.decisions.publish(QUESTION, **SCOPE, trial=trial)
    assert report["result"]["trial"]["custody_issues"] == [issue]
    assert report["result"]["trial"]["resolution"] == "UNVERIFIED_SOURCES"
    assert report["numerator"] == 0 < report["denominator"]


def test_completed_attempt_with_rejected_oracle_stays_in_assigned_denominator():
    registration, assignments, rows = inputs(design())
    index = next(i for i, row in enumerate(rows["finishes"]) if ":B:" in row.attempt_id)
    completion = rows["finishes"][index]
    rows["finishes"][index] = replace(completion, oracle_verified=False)
    assert rows["finishes"][index].disposition == "completed"
    assert rows["finishes"][index].oracle_sha256 == completion.oracle_sha256
    arm = reduce_rows(registration, assignments, rows)["arms"]["B"]
    assert arm["scheduled"] == arm["started"] == arm["completed"]
    assert arm["verified"] == arm["completed"] - 1
    assert arm["reasons"] == {"missing_or_failed_oracle": 1}


@pytest.mark.parametrize("path", sorted(pairs.PATHS))
def test_immutable_preregistration_assignments_and_pair_summary(tmp_path, path):
    conf = design(path=path)
    preregistration, assignments, evidence = trial(conf, strata=("a", "b"))
    assigned = assignments.record()
    for stratum in ("a", "b"):
        orders = Counter(block["order"] for block in assigned["blocks"] if block["stratum"] == stratum)
        assert abs(orders["AB"] - orders["BA"]) <= 1 and len(orders) == 2
    assigned["blocks"].clear()
    assert pairs.assign(preregistration) == assignments
    reduction = pairs.summarize(preregistration, assignments, evidence)
    result = reduction.record()
    for seal in (preregistration, assignments, evidence, reduction):
        assert pairs.publish(tmp_path, seal) == pairs.publish(tmp_path, seal)
        assert pairs.read(tmp_path, seal.digest) == seal
    assert pairs.replay(reduction, preregistration, assignments, evidence) == result
    assert result["resolution"] == "UNDER_TARGET"
    assert result["design"]["path"] == path
    assert result["arms"]["A"]["scheduled"] == 20 == result["arms"]["B"]["paired"]
    assert result["arms"]["A"]["capture"]["collector_cpu_ns_per_emitted"] is None
    assert result["arms"]["B"]["capture"]["collector_cpu_ns_per_emitted"] == 25
    assert result["point"]["full_wall_pct"] == 0
    assert result["physical_overhead"] == {
        "status": pairs.MISSING, "budget_resolution": None, "metrics": None,
    }
    with pytest.raises(ValueError, match="assignment disagrees"):
        pairs.summarize(preregistration, pairs.assign(trial(design(path=path, seed=1))[0]), evidence)
    published = tmp_path / f"{reduction.digest}.json"
    published.write_bytes(preregistration.data)
    with pytest.raises(ValueError, match="digest mismatch"):
        pairs.read(tmp_path, reduction.digest)


def test_detects_planted_work_delay_and_full_workflow_overhead():
    def delayed(_block, arm, _slot):
        return 140 if arm == "B" else 100

    summary = pairs.summarize(*trial(design(), latency=delayed, full_extra_ns=440)).record()
    assert summary["point"]["tail_delta_ns"] == 40
    assert summary["intervals"]["tail_delta_ns"]["interval"] == [40, 40]
    assert summary["point"]["work_wall_pct"] == 0
    assert summary["point"]["full_wall_pct"] == 4
    assert summary["point"]["full_goodput_loss_pct"] == pytest.approx(100 * (1 - 11000 / 11440))
    assert summary["resolution"] == "EXCEEDS_TARGET"
    full_only = pairs.summarize(*trial(design(), full_extra_ns=440)).record()
    assert full_only["point"]["tail_delta_ns"] == 0
    assert full_only["resolution"] == "EXCEEDS_TARGET"
    edge = pairs.summarize(*trial(design(), full_extra_ns=330)).record()
    assert edge["point"]["full_wall_pct"] == 3
    assert edge["resolution"] == "EXCEEDS_TARGET"


def test_missing_tail_drain_does_not_hide_independent_timing_or_qualify():
    registration, assignments, rows = inputs(design())
    idx = next(i for i, row in enumerate(rows["drains"]) if row.arm == "B")
    rows["drains"][idx] = replace(rows["drains"][idx], drained=1, disposition="PENDING_DRAIN")
    broken = reduce_rows(registration, assignments, rows)
    assert broken["resolution"] == "INCOMPLETE_WORKFLOW"
    assert broken["arms"]["B"]["verified"] == 20
    assert broken["arms"]["B"]["capture"]["counts"]["drained"] == 19
    assert any(arm["drain_issue"] == "incomplete_tail_drain"
               for block in broken["blocks"] for arm in block["arms"])
    assert broken["point"]["full_candidate_elapsed_ns"] == 99000
    rows["drains"][idx] = replace(rows["drains"][idx], drained=2, disposition="COMPLETE")
    assert reduce_rows(registration, assignments, rows)["resolution"] == "UNDER_TARGET"


def test_frames_do_not_create_independent_resets():
    conf = design(mode="aa", candidate_profile="off")
    reset_count = conf.min_blocks - 1

    for offsets in ((0,), tuple(range(0, 2000, 100))):
        result = pairs.summarize(*trial(conf, count=reset_count, offsets=offsets)).record()
        assert len(result["sessions"]) == reset_count
        assert result["arms"]["A"]["paired"] == reset_count * len(offsets)
        assert result["resolution"] == "INSUFFICIENT_PAIRS"


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP BL-03: session labels lack process and reset attestation")
def test_reused_process_cannot_attest_independent_resets():
    conf = design(mode="aa", candidate_profile="off")
    registration, assignments, rows = inputs(conf)
    # The synthetic acquisition reuses one process and reset behind distinct session labels.
    process_and_reset = {
        window.session_id: ("reused-process", "reused-reset") for window in rows["windows"]
    }
    assert len(process_and_reset) == conf.min_blocks
    assert len(set(process_and_reset.values())) == 1
    assert reduce_rows(registration, assignments, rows)["resolution"] != "NOISE_FLOOR"


def _stalled_offer_rows(*, independent_schedule):
    # The first frame holds the producer past the second fixed-rate deadline.
    deadlines = (0, 1000)
    conf = design(mode="aa", candidate_profile="off", min_coverage=0.5)
    offsets = deadlines if independent_schedule else deadlines[:1]
    registration, assignments, rows = inputs(conf, offsets=offsets, latency=lambda *_: 1500)
    for kind in ("arrivals", "finishes"):
        rows[kind] = [row for row in rows[kind] if row.attempt_id.endswith(":0")]
    return registration, assignments, rows


def test_stalled_frame_omissions_require_independent_schedule():
    result = reduce_rows(*_stalled_offer_rows(independent_schedule=True))
    for arm in ("A", "B"):
        assert result["arms"][arm]["dispositions"]["missed"] == len(result["sessions"])
    assert result["resolution"] == "ATTRITION_UNRESOLVED"


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP BL-05: a producer can omit deadlines from its own schedule")
def test_offer_log_without_independent_schedule_cannot_attest_assigned_tail():
    result = reduce_rows(*_stalled_offer_rows(independent_schedule=False))
    assert result["resolution"] != "NOISE_FLOOR"


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP BL-07: the documented T0 gate checks memory only")
def test_memory_only_t0_ignores_cpu_owner():
    plan = Path(__file__).resolve().parents[3] / "recovery" / "AA_WINDOW_1203.md"
    rule = "/MemAvailable/{exit !($2/1048576>=33)}"
    if f"awk '{rule}' /proc/meminfo" not in plan.read_text(encoding="utf-8").splitlines():
        # A changed T0 command triggers strict XPASS so this probe can be revisited.
        return

    meminfo = f"MemAvailable: {34 * 1024**2} kB\n"
    foreign_cpu_owners = {16: 4242}
    # Replay the documented filter on synthetic meminfo via stdin.
    gate = subprocess.run(["awk", rule], input=meminfo, text=True, capture_output=True)
    assert (gate.returncode == 0) == (not foreign_cpu_owners)


def test_operator_stop_and_late_loss_withhold_aa_floor():
    aa_conf = design(mode="aa", candidate_profile="off")
    registration, assignments, rows = inputs(aa_conf, sessions="aa")
    decision = trial(design())

    def check_floor(evidence_rows, expected_resolution, *, reusable):
        evidence = pairs.seal_evidence(assignments, **evidence_rows, origin="fixture")
        aa_trial = registration, assignments, evidence
        assert pairs.summarize(*aa_trial).record()["resolution"] == expected_resolution
        qualification = pairs.summarize(*decision, aa_trial=aa_trial).record()["noise_floor"]
        assert (qualification is not None) == reusable

    check_floor(rows, "NOISE_FLOOR", reusable=True)

    last_block = assignments.record()["blocks"][-1]
    last_block_prefix = f"{last_block['block_id']}:"
    first_arm_prefix = f"{last_block_prefix}{last_block['order'][0]}:"
    finished = rows["finishes"]
    stop_index = max(i for i, row in enumerate(finished) if row.attempt_id.startswith(first_arm_prefix))
    stopped = finished[:stop_index] + [replace(finished[stop_index], disposition="stopped")]
    check_floor({**rows, "finishes": stopped}, "SAFETY_STOP", reusable=False)

    late_loss = [row for row in finished if not row.attempt_id.startswith(last_block_prefix)]
    check_floor({**rows, "finishes": late_loss}, "INSUFFICIENT_PAIRS", reusable=False)


def test_insufficient_independent_pairs_and_pilot_separation():
    decision = pairs.summarize(*trial(design(), count=9)).record()
    assert decision["arms"]["A"]["paired"] == 18
    assert decision["resolution"] == "INSUFFICIENT_PAIRS"
    pilot = pairs.summarize(*trial(design(mode="pilot", min_blocks=3), count=3)).record()
    assert pilot["resolution"] == "PILOT"
    with pytest.raises(ValueError, match="insufficient preregistered"):
        design(min_blocks=9)


def test_whole_block_resampling_recomputes_arm_tails():
    def latency(block, arm, _slot):
        if block == "block00" and arm == "A":
            return 180
        if block == "block01" and arm == "B":
            return 270
        return 100

    conf = design()
    summary = pairs.summarize(*trial(conf, latency=latency)).record()
    assert summary["point"]["tail_delta_ns"] == 90
    assert summary["point"]["paired_median_ns"] == 0

    block_ids = [block["block_id"] for block in summary["blocks"]]
    rng = random.Random(conf.seed)
    expected = []
    for _ in range(conf.resamples):
        sampled = [block_ids[rng.randrange(len(block_ids))] for _ in block_ids]
        # Both attempts in a session travel together, so each arm's p95 is
        # the max for this fixture. Delta-of-quantiles is distinct from
        # the quantile of per-attempt differences.
        expected.append(max(latency(b, "B", 0) for b in sampled) -
                        max(latency(b, "A", 0) for b in sampled))
    expected.sort()
    assert summary["intervals"]["tail_delta_ns"] == {
        "interval": [expected[5], expected[233]], "defined_resamples": 240,
    }
    assert summary["intervals"]["tail_delta_ns"]["interval"] == [-80, 170]


def test_missed_off_schedule_unverified_output_and_clock_remain_in_denominator():
    registration, assignments, rows = inputs(design(min_coverage=.80))
    candidate = [row for row in rows["finishes"] if ":B:0" in row.attempt_id][:5]
    missing, off_schedule, wrong_oracle, wrong_output, other_clock = candidate
    rows["arrivals"] = [
        replace(row, offered=replace(row.offered, ns=row.offered.ns + 1))
        if row.attempt_id == off_schedule.attempt_id else row
        for row in rows["arrivals"] if row.attempt_id != missing.attempt_id
    ]
    replacement = {
       off_schedule: replace(off_schedule, started=replace(off_schedule.started, ns=off_schedule.started.ns + 1)),
        wrong_oracle: replace(wrong_oracle, oracle_sha256=None),
        wrong_output: replace(wrong_output, output_sha256="7" * 64),
        other_clock: replace(other_clock, finished=pairs.Tick("foreign", other_clock.finished.ns)),
    }
    rows["finishes"] = [replacement.get(row, row) for row in rows["finishes"] if row != missing]
    summary = reduce_rows(registration, assignments, rows)
    arm = summary["arms"]["B"]
    assert arm["scheduled"] == 20
    assert arm["offered"] == 19
    assert arm["dispositions"]["missed"] == 1
    assert arm["reasons"] == {
        "incomparable_or_invalid_terminal": 1, "missing_arrival": 1,
        "missing_or_failed_oracle": 1, "off_schedule_arrival": 1,
    }
    assert arm["paired"] == 15
    assert summary["discordant_pairs"] == {"unverified_arm": 4, "output_mismatch": 1}
    assert summary["resolution"] == "INSUFFICIENT_COVERAGE"


def test_duplicate_witness_idempotent_conflict_visible_and_stop_results_terminal():
    registration, assignments, rows = inputs(design())
    reference = reduce_rows(registration, assignments, rows)
    first = rows["finishes"][0]
    rows["finishes"].append(first)
    assert reduce_rows(registration, assignments, rows)["arms"] == reference["arms"]
    rows["finishes"][-1] = replace(first, disposition="stopped")
    with pytest.raises(ValueError, match="conflicting immutable"):
        reduce_rows(registration, assignments, rows)
    rows["finishes"][0] = rows["finishes"].pop()
    rows["windows"] = rows["windows"][1:]
    summary = reduce_rows(registration, assignments, rows)
    assert summary["resolution"] == "SAFETY_STOP"
    arm = first.attempt_id.split(":")[1]
    assert summary["arms"][arm]["dispositions"]["stopped"] == 1


def test_aa_control_requires_independence_and_matching_offered_load():
    conf = design()
    decision = trial(conf, latency=lambda _block, arm, _slot: 90 if arm == "B" else 100)
    aa_conf = design(mode="aa", candidate_profile="off")
    comparator = trial(aa_conf, sessions="calibration")
    summary = pairs.summarize(*decision, aa_trial=comparator).record()
    assert summary["noise_floor"]["bounds"]["tail_delta_ns"]["interval"] == [0, 0]
    assert not summary["tail_supports_worthwhile_gain"]
    for wrong in (trial(aa_conf), trial(aa_conf, sessions="calibration", strata=("other",))):
        summary = pairs.summarize(*decision, aa_trial=wrong).record()
        assert summary["noise_floor"] is None
        assert "comparable_independent_aa" in summary["missing"]
    asserted_live = trial(replace(conf, owner_binding_sha256=BINDING), origin="live")
    assert pairs.summarize(*asserted_live, verified_owner_binding_sha256=BINDING).record()[
        "physical_overhead"]["status"] == pairs.MISSING


def test_short_p6_and_a_only_p4_withhold_aa():
    aa_conf = design(mode="aa", candidate_profile="off")
    decision = trial(design())

    short_p6 = trial(aa_conf, count=5, sessions="p6")
    assert pairs.summarize(*short_p6).record()["resolution"] == "INSUFFICIENT_PAIRS"
    assert pairs.summarize(*decision, aa_trial=short_p6).record()["noise_floor"] is None

    registration, assignments, rows = inputs(aa_conf, sessions="p4")
    for kind in ("arrivals", "finishes"):
        rows[kind] = [row for row in rows[kind] if row.attempt_id.split(":")[1] == "A"]
    for kind in ("windows", "drains"):
        rows[kind] = [row for row in rows[kind] if row.arm == "A"]
    evidence = pairs.seal_evidence(assignments, **rows, origin="fixture")
    a_only_p4 = (registration, assignments, evidence)
    assert pairs.summarize(*a_only_p4).record()["resolution"] == "INCOMPLETE_WORKFLOW"
    assert pairs.summarize(*decision, aa_trial=a_only_p4).record()["noise_floor"] is None


@pytest.mark.parametrize("order", ["ABBA", "BAAB"])
@pytest.mark.parametrize("damage", ["missing", "swapped", "reused", "renamed_launch"])
def test_rea_replay_requires_distinct_receipt_for_each_position(tmp_path, monkeypatch, order, damage):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "toolkit"))
    from aa_reduce import replay

    block = {"id": "block", "order": order}
    native = {"value_id": "nominal", "runs": [{"transport": "mcp", "dispatch_ns": 100}]}
    stdout = json.dumps(native).encode()
    raw = tmp_path / "raw" / block["id"]
    raw.mkdir(parents=True)
    spec = {
        "blocks": [block], "face": "slot.inspect", "endpoint": "mcp/dispatch/p50",
        "stratum": "load", "horizon_ns": 2000, "cpus": [], "seed": 36,
        "resamples": 240, "historical_half_width_pp": 1,
        "target_half_width_pp": 5, "historical_scale_factor": 10,
    }
    (tmp_path / "design.json").write_text(json.dumps(spec))
    samples = []
    for position, arm in enumerate(order, 1):
        name = f"{position}-{arm}"
        samples.append({"arm": arm, "endpoint_ns": 100, "receipt": name, "native_value_id": "nominal"})
        argv = ["scope-entry", str(raw / f"{name}.scope.json"), spec["face"], "nominal"]
        launch = {"rc": 0, "pid": position, "argv": argv, "stdout_sha256": sha256(stdout).hexdigest(),
                  "stderr_sha256": sha256(b"").hexdigest()}
        (raw / f"{name}.launch.json").write_text(json.dumps(launch))
        (raw / f"{name}.scope.json").write_text(json.dumps({"pid": position, "verified": True}))
        (raw / f"{name}.stdout").write_bytes(stdout)
        (raw / f"{name}.stderr").write_bytes(b"")
    receipt = {"block_id": block["id"], "status": "COMPLETE", "samples": samples}
    path = raw / "block.json"
    path.write_text(json.dumps(receipt))
    assert replay(tmp_path)["valid_blocks"] == 1

    first, last = samples[0]["receipt"], samples[-1]["receipt"]
    if damage == "missing":
        samples.pop()
        path.write_text(json.dumps(receipt))
        assert replay(tmp_path)["disposition"] == "FAIL"
        return
    if damage == "renamed_launch":
        for suffix in ("launch.json", "scope.json"):
            (raw / f"{first}.{suffix}").write_bytes((raw / f"{last}.{suffix}").read_bytes())
    else:
        samples[0]["receipt"] = last
        if damage == "swapped":
            samples[-1]["receipt"] = first
        path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="receipt disagrees with assigned position"):
        replay(tmp_path)


@pytest.mark.parametrize("plant", ["second_period", "lagged_state", "sham"])
def test_aa_order_gate_detects_period_and_lagged_effects(plant):
    conf = design(mode="aa", candidate_profile="off", min_worthwhile_ns=20)
    registration, assignments, rows = inputs(conf)
    orders = {block["block_id"]: block["order"] for block in assignments.record()["blocks"]}
    for index, row in enumerate(rows["finishes"]):
        block, arm, slot = row.attempt_id.split(":")
        if arm == orders[block][1] and (
            plant == "second_period" or (plant == "lagged_state" and slot == "1")
        ):
            rows["finishes"][index] = replace(row, finished=replace(row.finished, ns=row.finished.ns + 40))

    result = reduce_rows(registration, assignments, rows)
    assert result["point"]["tail_delta_ns"] == 0
    if plant == "sham":
        assert result["resolution"] == "NOISE_FLOOR"
    else:
        assert result["resolution"] == "ORDER_SENSITIVE"


def test_aa_tail_withholds_a_single_reset_burst():
    conf = design(mode="aa", candidate_profile="off")
    offsets = tuple(range(60))

    def concentrated(block, _arm, slot):
        return 1500 if block == "block00" and slot < 36 else 100

    def dispersed(block, _arm, slot):
        return 1500 if int(block[-2:]) < 6 and slot < 6 else 100

    for latency, expected in ((dispersed, "NOISE_FLOOR"), (concentrated, "INSUFFICIENT_TAIL_SUPPORT")):
        result = pairs.summarize(*trial(conf, latency=latency, offsets=offsets)).record()
        assert result["point"]["baseline_p95_ns"] == result["point"]["candidate_p95_ns"] == 1500
        assert result["intervals"]["tail_delta_ns"]["interval"] == [0, 0]
        assert result["resolution"] == expected


@pytest.mark.parametrize(("candidate", "expected"), [
    ("near_zero", "NOISE_FLOOR"),
    ("offset", "AA_OUTSIDE_EQUIVALENCE"),
    ("wide", "INSUFFICIENT_PRECISION"),
])
def test_aa_floor_requires_equivalence_and_precision(candidate, expected):
    def latency(block, arm, _slot):
        if arm == "A" or candidate == "near_zero":
            return 100
        if candidate == "offset":
            return 125
        return 115 if block == "block00" else 85

    conf = design(mode="aa", candidate_profile="off", min_worthwhile_ns=20)
    result = pairs.summarize(*trial(conf, latency=latency)).record()
    assert result["intervals"]["tail_delta_ns"]["interval"] == {
        "near_zero": [0, 0], "offset": [25, 25], "wide": [-15, 15],
    }[candidate]
    assert result["resolution"] == expected


def test_aa_control_requires_matching_load_profile_weights():
    conf = design()
    decision = trial(conf, strata=("busy", "busy", "idle"), count=12)
    aa = design(mode="aa", candidate_profile="off")
    same_weights = trial(aa, sessions="matching", strata=("busy", "idle", "busy"), count=15)
    reversed_weights = trial(aa, sessions="reversed", strata=("busy", "idle", "idle"), count=12)
    assert pairs.summarize(*decision, aa_trial=same_weights).record()["noise_floor"] is not None
    assert pairs.summarize(*decision, aa_trial=reversed_weights).record()["noise_floor"] is None


def test_run_script_preserves_scope_command_status_and_arguments():
    runner = Path(__file__).with_name("run.sh")
    cmd = [runner, "--", "bash", "-c", 'test "$1" = "two words" && exit 23', "trial", "two words"]
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert result.returncode == 23, result.stderr


def archive_rows(tmp_path, rows, extra=(), *, legacy_windows=False):
    tmp_path.mkdir(exist_ok=True)
    paths = {producer: tmp_path / f"{producer}.jsonl" for producer in ("outer", "capture")}
    approved = {producer: pairs.export_policy(path, producer)
                for producer, path in paths.items()}
    archive = Archive(tmp_path / "store", approved, max_cut_bytes=100000, disk_reserve_bytes=1)
    grouped = {key: [] for key in paths}
    for kind, listed in rows.items():
        for i, row in enumerate(listed):
            producer = row.producer_id if kind == "drains" else row.witness_id
            grouped[producer].append((kind, i, row))
    for producer, listing in grouped.items():
        native = [pairs.native_row(row) for _, _, row in listing]
        if legacy_windows:
            for row in native:
                if row["kind"] == "windows":
                    row["body"] = {key: value for key, value in row["body"].items()
                                   if key not in pairs._RESOURCE_DIAGNOSTICS}
        native.extend(pairs.native_row(row) for row in extra if row.witness_id == producer)
        paths[producer].write_text("".join(json.dumps(row) + "\n" for row in native))
        manifest = archive.publish_cut(producer, "trial")
        closed = archive.read_cut(manifest["cut_id"])
        for (kind, i, row), entry in zip(listing, closed["rows"][:len(listing)], strict=True):
            coordinate = entry["coordinate"]
            rows[kind][i] = replace(row, source=pairs.Source(
                coordinate["cut_id"], coordinate["digest"], coordinate["line"],
            ))
    return archive


def test_live_label_requires_owner_binding_and_actual_closed_cut_coordinates(tmp_path):
    conf = design(owner_binding_sha256=BINDING)
    registration, assignments, rows = inputs(conf)
    archive = archive_rows(tmp_path, rows, legacy_windows=True)
    evidence = pairs.seal_evidence(assignments, **rows, origin="live")
    options = {"archive": archive, "verified_owner_binding_sha256": BINDING}
    summary = pairs.summarize(registration, assignments, evidence, **options)
    assert summary.record()["physical_overhead"]["status"] == "MEASURED"
    assert summary.record()["physical_overhead"]["budget_resolution"] is None
    archive.reindex()
    assert pairs.replay(summary, registration, assignments, evidence, **options) == summary.record()
    assert pairs.summarize(registration, assignments, evidence, archive=archive).record()[
        "physical_overhead"]["status"] == pairs.MISSING
    row = rows["finishes"][0]
    rows["finishes"][0] = replace(row, source=replace(row.source, digest="9" * 64))
    foreign = pairs.seal_evidence(assignments, **rows, origin="live")
    assert pairs.summarize(registration, assignments, foreign, **options).record()[
        "physical_overhead"]["status"] == pairs.MISSING


@pytest.mark.parametrize("scenario", ["clean", "selected_stop", "omitted_stop", "conflicting_coordinate"])
def test_fixture_archive_audits_selected_coordinates_and_discovers_stops(tmp_path, scenario):
    registration, assignments, rows = inputs(design())
    stop = replace(rows["finishes"][0], disposition="stopped")
    if scenario == "selected_stop":
        rows["finishes"][0] = stop
    extra = [stop] if scenario == "omitted_stop" else []
    archive = archive_rows(tmp_path, rows, extra)
    if scenario == "conflicting_coordinate":
        rows["finishes"][1] = replace(rows["finishes"][1], source=rows["finishes"][0].source)
    evidence = pairs.seal_evidence(assignments, **rows, origin="fixture")
    summary = pairs.summarize(registration, assignments, evidence, archive=archive)
    result = summary.record()

    if scenario in {"selected_stop", "omitted_stop"}:
        assert result["resolution"] == "SAFETY_STOP"
        cut = archive.read_cut(rows["finishes"][0].source.cut_id)
        (coordinate,) = [entry["coordinate"] for entry in cut["rows"]
                         if entry["row"] == pairs.native_row(stop)]
        assert result["custody_stops"] == [{"kind": "independent_trial_stop", "attempt_id": stop.attempt_id,
                                             "coordinate": coordinate}]
        assert ("omitted_owner_stop" in result["custody_issues"]) == (scenario == "omitted_stop")
    elif scenario == "conflicting_coordinate":
        assert result["resolution"] == "UNVERIFIED_CUSTODY"
        assert "conflicting_selected_coordinate" in result["custody_issues"]
    else:
        assert result["resolution"] == "UNDER_TARGET"
        assert result["custody_issues"] == []
        assert summary == pairs.summarize(registration, assignments, evidence)

    assert result["physical_overhead"]["status"] == pairs.MISSING
    archive.reindex()
    assert pairs.replay(summary, registration, assignments, evidence, archive=archive) == result


def test_fixture_aa_custody_stop_withholds_decision(tmp_path):
    conf = design()
    registration, assignments, rows = inputs(conf)
    reference, ref_assignments, ref_rows = inputs(
        replace(conf, mode="aa", candidate_profile="off"), sessions="aa", block_prefix="aa",
    )
    stop = replace(ref_rows["finishes"].pop(0), disposition="stopped")
    combined = {kind: entries + ref_rows[kind] for kind, entries in rows.items()}
    archive = archive_rows(tmp_path, combined, [stop])
    for kind, entries in combined.items():
        rows[kind], ref_rows[kind] = entries[:len(rows[kind])], entries[len(rows[kind]):]
    evidence = pairs.seal_evidence(assignments, **rows, origin="fixture")
    control = pairs.seal_evidence(ref_assignments, **ref_rows, origin="fixture")
    assert pairs.summarize(registration, assignments, evidence, archive=archive).record()[
        "resolution"] == "UNDER_TARGET"
    result = pairs.summarize(registration, assignments, evidence, archive=archive,
                             aa_trial=(reference, ref_assignments, control)).record()
    assert result["resolution"] == "SAFETY_STOP"
    assert "omitted_owner_stop" in result["custody_issues"]
    (witness,) = result["custody_stops"]
    assert witness["attempt_id"] == stop.attempt_id
    assert result["noise_floor"] is None


def test_zero_reference_tail_keeps_relative_effect_undefined():
    result = pairs.summarize(*trial(design(), latency=lambda _block, _arm, _slot: 0)).record()
    assert result["point"]["baseline_p95_ns"] == 0
    assert result["point"]["tail_delta_ns"] == 0
    assert result["point"]["tail_delta_pct"] is None
    assert result["point"]["paired_median_pct"] is None
    assert result["point"]["relative_pairs"] == 0
    assert result["resolution"] == "UNDEFINED_EFFECT"


def test_full_cut_retracts_omitted_or_conflicting_rows(tmp_path):
    for scenario in ("omitted_stop", "conflicting_stop", "unrelated_conflict", "equivalent_replay"):
        registration, assignments, rows = inputs(design(owner_binding_sha256=BINDING))
        finish = rows["finishes"][0]
        stop = replace(finish, disposition="stopped")
        if scenario == "omitted_stop":
            rows["finishes"].pop(0)
            extra = [stop]
        elif scenario == "conflicting_stop":
            extra = [stop]
        elif scenario == "unrelated_conflict":
            other = replace(finish, attempt_id="outside:A:0")
            extra = [other, replace(other, disposition="failed")]
        else:
            rows["finishes"].append(finish)
            extra = [replace(finish, attempt_id="outside:A:0")]
        archive = archive_rows(tmp_path / scenario, rows, extra)
        evidence = pairs.seal_evidence(assignments, **rows, origin="live")
        result = pairs.summarize(registration, assignments, evidence, archive=archive,
                                 verified_owner_binding_sha256=BINDING).record()
        if scenario == "equivalent_replay":
            assert result["resolution"] == "UNDER_TARGET"
            assert result["custody_issues"] == []
            assert result["physical_overhead"]["status"] == "MEASURED"
            assert result["arms"]["A"]["paired"] == 20
            continue
        assert result["physical_overhead"]["status"] == pairs.MISSING
        assert result["physical_overhead"]["budget_resolution"] is None
        if scenario == "unrelated_conflict":
            assert result["resolution"] == "UNVERIFIED_CUSTODY"
            assert result["custody_issues"] == ["immutable_native_key_conflict"]
            continue
        assert result["resolution"] == "SAFETY_STOP"
        assert "omitted_owner_stop" in result["custody_issues"]
        assert "omitted_relevant_native_row" in result["custody_issues"]
        assert ("immutable_native_key_conflict" in result["custody_issues"]) == (
            scenario == "conflicting_stop"
        )


@pytest.mark.parametrize("profile", ["off", "boundary", "sampled"])
def test_symmetric_product_and_matching_aa_seal_comparison_identities(profile):
    product = design(reference_profile=profile, candidate_profile=profile,
                     baseline_id="old-build", candidate_id="new-build", min_worthwhile_ns=20)
    registration, assignments, evidence = trial(
        product, latency=lambda _block, arm, _slot: 70 if arm == "B" else 100,
    )
    assert registration.record()["endpoints"]["reference"] == profile
    assert registration.record()["design"]["baseline_id"] == "old-build"
    assert registration.record()["design"]["candidate_id"] == "new-build"
    aa = trial(replace(product, mode="aa", candidate_id="old-build"), sessions="aa")
    result = pairs.summarize(registration, assignments, evidence, aa_trial=aa).record()
    assert result["resolution"] == "UNDER_TARGET"
    assert result["tail_supports_worthwhile_gain"]
    assert result["physical_overhead"]["status"] == pairs.MISSING
    wrong_aa = trial(replace(product, mode="aa", reference_profile="disabled",
                             candidate_profile="disabled", candidate_id="old-build"), sessions="aa")
    assert pairs.summarize(registration, assignments, evidence, aa_trial=wrong_aa).record()[
        "noise_floor"] is None
    with pytest.raises(ValueError, match="A/A must compare"):
        replace(product, mode="aa")
    with pytest.raises(ValueError, match="capture change requires"):
        replace(product, reference_profile="diagnostic")


def test_wave_two_preregistration_still_replays():
    registration = trial(design())[0].record()
    for key in ("reference_profile", "baseline_id", "candidate_id"):
        del registration["design"][key]
    del registration["endpoints"]["secondary"][-3:]
    legacy = pairs.Seal(pairs._canonical(registration))
    assert pairs.assign(legacy).record()["registration"] == legacy.digest
    registration["endpoints"]["reference"] = "sampled"
    with pytest.raises(ValueError, match="invalid preregistration"):
        pairs.assign(pairs.Seal(pairs._canonical(registration)))


def test_live_product_replay_cannot_supply_capture_overhead(tmp_path):
    product = design(reference_profile="boundary", candidate_id="new-build",
                     owner_binding_sha256=BINDING)
    registration, assignments, rows = inputs(product)
    archive = archive_rows(tmp_path, rows)
    evidence = pairs.seal_evidence(assignments, **rows, origin="live")
    result = pairs.summarize(registration, assignments, evidence, archive=archive,
                             verified_owner_binding_sha256=BINDING).record()
    assert result["live_workflow_verified"]
    assert result["resolution"] == "UNDER_TARGET"
    assert result["physical_overhead"]["status"] == pairs.MISSING
    assert result["physical_overhead"]["budget_resolution"] is None


def test_witness_rejection_overlapping_order_and_launcher_flags():
    registration, assignments, rows = inputs(design())
    arrival, finish = rows["arrivals"][0], rows["finishes"][2]
    rows["arrivals"][0] = replace(arrival, witness_id="imposter")
    rows["arrivals"][1] = replace(rows["arrivals"][1], offered=pairs.Tick("foreign", 0))
    rows["finishes"][2] = replace(finish, witness_id="imposter")
    # Another complete block has individually valid but overlapping arm windows.
    old, new = rows["windows"][2:4]
    rows["windows"][2] = replace(old, workflow_end=replace(old.workflow_end, ns=new.opened.ns + 1))
    result = reduce_rows(registration, assignments, rows)
    arm = arrival.attempt_id.split(":")[1]
    assert result["arms"][arm]["offered"] == 18
    assert result["arms"][arm]["reasons"]["unbound_or_incomparable_arrival"] == 2
    assert result["arms"][arm]["dispositions"]["rejected"] == 2
    assert result["arms"][finish.attempt_id.split(":")[1]]["reasons"]["unbound_terminal"] == 1
    assert result["discordant_pairs"]["incomparable_or_overlapping_block_order"] == 2
    assert result["arms"]["A"]["paired"] == 16
    assert result["blocks"][1]["ratios"]["work_wall_pct"] is None
    rejected = subprocess.run([Path(__file__).with_name("run.sh"), "--help"],
                              capture_output=True, text=True, check=False)
    assert rejected.returncode == 64
    assert "usage:" in rejected.stderr


def test_budget_breach_precedes_precision_and_blocks_worthwhile_gain():
    def varying_tail(block, arm, _slot):
        return 100 if arm == "A" else (150 if block == "block00" else 110)

    product = design(reference_profile="boundary", candidate_id="new-build", min_worthwhile_ns=1)
    result = pairs.summarize(*trial(product, latency=varying_tail)).record()
    assert result["intervals"]["tail_delta_ns"]["interval"] == [10, 50]
    assert result["resolution"] == "EXCEEDS_TARGET"
    control = trial(replace(product, mode="aa", candidate_id=product.baseline_id), sessions="aa")
    faster = lambda _block, arm, _slot: 70 if arm == "B" else 100
    result = pairs.summarize(*trial(product, latency=faster, full_extra_ns=440),
                             aa_trial=control).record()
    assert result["resolution"] == "EXCEEDS_TARGET"
    assert not result["tail_supports_worthwhile_gain"]

    def slight_variation(block, arm, _slot):
        return 1020 if block == "block00" and arm == "B" else 1000

    overhead = design(min_worthwhile_ns=1)
    result = pairs.summarize(*trial(overhead, latency=slight_variation)).record()
    assert result["intervals"]["tail_delta_ns"]["interval"] == [0, 20]
    assert result["resolution"] == "UNDER_TARGET"


def test_attrition_can_reverse_budget_but_pilot_is_separate():
    cases = (
        (design(min_coverage=.8), 10, 0, "ATTRITION_UNRESOLVED"),
        (design(min_coverage=.8), 10, 440, "EXCEEDS_TARGET"),
        (design(min_coverage=.8), 80, 0, "UNDER_TARGET"),
        (design(mode="pilot", min_blocks=3, min_coverage=.8), 3, 0, "PILOT"),
    )
    for conf, count, extra, expected in cases:
        registration, assignments, rows = inputs(conf, count=count, full_extra_ns=extra)
        rows["finishes"].pop(next(i for i, row in enumerate(rows["finishes"]) if ":B:" in row.attempt_id))
        result = reduce_rows(registration, assignments, rows)
        assert result["resolution"] == expected
        assert result["arms"]["B"]["paired"] + 1 == result["arms"]["B"]["scheduled"]
        assert bool(result["attrition_sensitivity"]) == (expected != "PILOT")


def test_stratum_noise_cpu_p50_and_resource_scopes():
    conf = design()
    registration, assignments, rows = inputs(
        conf, strata=("busy", "idle"), full_extra_ns=110,
        latency=lambda block, arm, _slot: 120 if block[-1] in "02468" and arm == "B" else 100,
    )
    rows["windows"] = [
        replace(row, owned_memory_psi_us=i, owned_major_faults=1, owned_minor_faults=2,
                owned_workingset_refaults=3, host_swap_in_pages=4, host_swap_out_pages=5,
                peak_rss_bytes=100 + i, min_host_mem_available_bytes=1000 - i,
                deferred_reducer_cpu_ns=10 if row.arm == "B" else None)
        for i, row in enumerate(rows["windows"])
    ]
    aa = trial(design(mode="aa", candidate_profile="off"), sessions="aa", strata=("busy", "idle"),
               latency=lambda block, arm, _slot: 101 if block[-1] in "02468" and arm == "B" else 100)
    evidence = pairs.seal_evidence(assignments, **rows, origin="fixture")
    result = pairs.summarize(registration, assignments, evidence, aa_trial=aa).record()
    busy = result["by_stratum"]["busy"]
    assert busy["blocks"] == 5
    assert busy["point"]["p50_delta_ns"] == 20
    assert busy["intervals"]["p50_delta_pct"]["interval"] == [20, 20]
    assert result["noise_floor"] is not None
    assert busy["aa_relative_noise_floor_pct"] is None
    assert busy["arm_diagnostics"]["B"]["owned_major_faults"]["value"] == 5
    assert result["by_stratum"]["idle"]["aa_relative_noise_floor_pct"] is None
    assert result["intervals"]["cpu_pct"]["interval"] == [100, 100]
    assert result["blocks"][0]["ratios"]["full_wall_pct"] == 1
    diagnostics = result["arms"]["B"]["diagnostics"]
    indices = [i for i, row in enumerate(rows["windows"]) if row.arm == "B"]
    assert diagnostics["owned_memory_psi_us"]["value"] == sum(indices)
    assert diagnostics["owned_major_faults"]["value"] == 10
    assert diagnostics["owned_minor_faults"]["value"] == 20
    assert diagnostics["owned_workingset_refaults"]["value"] == 30
    assert diagnostics["host_swap_in_pages"]["value"] == 40
    assert diagnostics["host_swap_out_pages"]["value"] == 50
    assert diagnostics["peak_rss_bytes"]["value"] == 100 + max(indices)
    assert diagnostics["min_host_mem_available_bytes"]["value"] == 1000 - max(indices)


def test_seal_retry_skips_writes_and_refuses_symlinks(tmp_path, monkeypatch):
    seal = trial(design())[0]
    target = pairs.publish(tmp_path, seal)
    assert pairs.read(tmp_path, seal.digest) == seal

    def unexpected_write(*_args, **_kwargs):
        pytest.fail("attempted to stage or sync an already verified seal")

    monkeypatch.setattr(pairs, "NamedTemporaryFile", unexpected_write)
    monkeypatch.setattr(pairs.os, "fsync", unexpected_write)
    assert pairs.publish(tmp_path, seal) == target
    original = tmp_path / "original"
    target.rename(original)
    target.symlink_to(original)
    with pytest.raises(ValueError, match="symlink seal"):
        pairs.read(tmp_path, seal.digest)
    with pytest.raises(ValueError, match="symlink seal"):
        pairs.publish(tmp_path, seal)


def test_seal_retry_recovers_interrupt_between_link_and_directory_sync(tmp_path, monkeypatch):
    seal = trial(design())[0]

    def interrupted(_directory):
        raise OSError("interrupted directory sync")

    sync = pairs._sync_directory
    with monkeypatch.context() as fault:
        fault.setattr(pairs, "_sync_directory", interrupted)
        with pytest.raises(OSError, match="interrupted"):
            pairs.publish(tmp_path, seal)
    checked = []

    def record_sync(directory):
        sync(directory)
        checked.append(directory)

    def unexpected_stage(*_args, **_kwargs):
        pytest.fail("retry staged another copy of the seal")

    monkeypatch.setattr(pairs, "NamedTemporaryFile", unexpected_stage)
    monkeypatch.setattr(pairs, "_sync_directory", record_sync)
    target = pairs.publish(tmp_path, seal)
    assert checked == [tmp_path]
    assert list(tmp_path.iterdir()) == [target]
    assert pairs.read(tmp_path, seal.digest) == seal
    assert pairs.publish(tmp_path, seal) == target
    assert checked == [tmp_path]


@pytest.mark.parametrize("producer", ["outer", "capture"])
def test_design_refuses_self_attested_stat_authority(producer):
    assert design(stat_authority_id="independent").stat_authority_id == "independent"
    with pytest.raises(ValueError, match="independent STAT authority required"):
        design(stat_authority_id=producer)


@pytest.mark.parametrize("complete", [True, False])
def test_v5_incomplete_window_cannot_prove_common_censoring(complete):
    conf = design(mode="pilot")
    registration, assignments, rows = inputs(conf, offsets=(0,) * 20)
    block = assignments.record()["blocks"][0]["block_id"]
    rows["finishes"] = [row for row in rows["finishes"] if row.attempt_id != f"{block}:B:19"]
    if not complete:
        rows["drains"] = [row for row in rows["drains"] if (row.block_id, row.arm) != (block, "B")]
    evidence = pairs.seal_evidence(assignments, **rows, origin="fixture")
    report = pairs.summarize(registration, assignments, evidence, floor_only=True).record()
    rank = report["blocks"][0]["assigned_ranks"]["p95"][1]
    assert (rank["rank"], rank["timely"]) == (19, 19)
    assert (rank["value_ns"], rank["reason"]) == ((100, None) if complete else (None, "arbitrary_missingness"))


@pytest.mark.parametrize("status,expected_rank,reason", [
    ("failed", None, "arbitrary_missingness"), ("oracle", None, "arbitrary_missingness"),
    ("timeout", 100, None), ("late", 100, None),
    ("early_censor", None, "arbitrary_missingness"), ("at_deadline", 100, None),
])
def test_v5_only_common_deadline_losses_preserve_observable_assigned_rank(status, expected_rank, reason):
    conf = design(mode="pilot", min_worthwhile_ns=0)
    registration, assignments, rows = inputs(conf, offsets=(0,) * 100)
    for i, row in reversed(list(enumerate(rows["finishes"]))):
        if not (row.attempt_id.split(":")[-2] == "B" and int(row.attempt_id.split(":")[-1]) >= 95):
            continue
        if status == "timeout":
            rows["finishes"].pop(i)
        else:
            rows["finishes"][i] = replace(
                row, finished=replace(row.finished, ns=row.started.ns + {
                    "early_censor": 1, "at_deadline": 2000,
                }.get(status, 2001)),
                disposition={"failed": "failed", "early_censor": "censored",
                             "at_deadline": "censored"}.get(status, "completed"),
                oracle_verified=status != "oracle",
            )
    evidence = pairs.seal_evidence(assignments, **rows, origin="fixture")
    report = pairs.summarize(registration, assignments, evidence, floor_only=True).record()
    rank = report["blocks"][0]["assigned_ranks"]["p95"][1]
    assert (rank["rank"], rank["value_ns"], rank["reason"]) == (95, expected_rank, reason)
    loss = {"failed": "failed", "oracle": "missing_or_failed_oracle",
            "late": "past_horizon", "timeout": "missing_terminal",
            "early_censor": "censored", "at_deadline": "horizon_timeout"}[status]
    assert report["arms"]["B"]["reasons"] == {loss: 50}


@pytest.mark.parametrize("loss,latency,slots,expected", [
    ("late", 1800, 20, "EXCEEDS_TARGET"), ("failed", 1800, 20, "EXCEEDS_TARGET"),
    ("late", 90, 100, "UNDER_TARGET"), ("mismatch", 90, 100, "ATTRITION_UNRESOLVED"),
    ("failed", 90, 100, "UNDEFINED_EFFECT"),
])
def test_v5_attrition_preserves_demonstrated_harm_and_observable_gain(loss, latency, slots, expected):
    conf = design(min_worthwhile_ns=0, min_coverage=.90)
    registration, assignments, rows = inputs(conf, offsets=(0,) * slots,
                                            latency=lambda _, arm, __: latency if arm == "B" else 100)
    rows["finishes"] = [replace(
        row, finished=replace(row.finished, ns=row.started.ns + (2001 if loss != "mismatch" else latency)),
        disposition="failed" if loss == "failed" else "completed",
        output_sha256=WORKLOAD if loss == "mismatch" else row.output_sha256,
    ) if row.attempt_id.endswith(f":B:{slots - 1}") else row for row in rows["finishes"]]
    report = pairs.summarize(registration, assignments, pairs.seal_evidence(
        assignments, **rows, origin="fixture",
    ), floor_only=True).record()
    assert report["resolution"] == expected


@pytest.mark.parametrize("bad", [True, 1.5, {"numerator": 2, "denominator": 4},
                                  {"numerator": -1, "denominator": -2},
                                  {"numerator": 1, "denominator": 1}])
def test_v5_exact_ns_rejects_noncanonical_operands(bad):
    assert pairs.exact_ns({"numerator": -1, "denominator": 2}) == Fraction(-1, 2)
    assert pairs.exact_ns(-1) == -1
    with pytest.raises(ValueError, match="invalid exact"):
        pairs.exact_ns(bad)


def test_v5_paired_tail_uses_within_block_effect_and_exact_median():
    values = ((100, 90), (200, 190), (150, 300))
    conf = design(mode="pilot")
    report = pairs.summarize(*trial(conf, count=3, offsets=(0,), latency=lambda block, arm, _:
        values[int(block[-2:])]["AB".index(arm)]), floor_only=True).record()
    assert report["point"]["tail_delta_ns"] == -10
    assert report["point"]["candidate_p95_ns"] - report["point"]["baseline_p95_ns"] == 40
    even = pairs.summarize(*trial(conf, count=2, offsets=(0,), latency=lambda block, arm, _:
        100 if arm == "A" else 94 + int(block[-2:])), floor_only=True).record()
    assert even["point"]["paired_median_ns"] == {"numerator": -11, "denominator": 2}


def test_v5_bootstrap_preserves_ab_ba_support_per_draw():
    conf = design(mode="pilot")
    registration, assignments, rows = inputs(conf, count=4, offsets=(0,))
    orders = {block["block_id"]: block["order"] for block in assignments.record()["blocks"]}
    rows["finishes"] = [replace(row, finished=replace(
        row.finished, ns=row.started.ns + (90 if orders[row.attempt_id.split(":")[0]] == "AB" else 130),
    )) if row.attempt_id.endswith(":B:0") else row for row in rows["finishes"]]
    evidence = pairs.seal_evidence(assignments, **rows, origin="fixture")
    report = pairs.summarize(registration, assignments, evidence, floor_only=True).record()
    assert report["intervals"]["tail_delta_ns"]["interval"] == [10, 10]


@pytest.mark.parametrize("quiet,noisy,max_harm,reason", [
    (0, -20, 1000, "benefit_not_resolved_above_matched_aa_floor"),
    (-2, -99, 1000, "benefit_not_resolved_above_matched_aa_floor"),
    (-2, -100, 1000, "benefit_at_matched_aa_floor"),
    (-2, -101, 1000, "benefit_clears_matched_aa_floor"),
    (-3, -120, 1000, "benefit_clears_matched_aa_floor"),
    (-250, 100, 1000, "benefit_not_resolved_above_matched_aa_floor"),
    (-250, 101, 1000, "protected_stratum_tail_unresolved"),
    (-250, 50, 50, "benefit_not_resolved_above_matched_aa_floor"),
    (-250, 51, 50, "protected_stratum_tail_unresolved"),
])
def test_v5_requires_stratum_matched_floors(quiet, noisy, max_harm, reason):
    conf = design(min_worthwhile_ns=0, aa_resolution_ns=1, max_tail_harm_ns=max_harm)
    load = {"count": 20, "strata": ("quiet", "noisy"), "offsets": (0,)}
    reg, assigned, rows = inputs(replace(conf, mode="aa", candidate_profile="off"), sessions="control", **load,
                                 latency=lambda *_: 1000)
    effects = {}
    seen = Counter()
    for block in assigned.record()["blocks"]:
        if block["stratum"] == "noisy":
            order = block["order"]
            effects[block["block_id"]] = (-100, -100, 0, 100, 100)[seen[order]]
            seen[order] += 1
    rows["finishes"] = [replace(row, finished=replace(
        row.finished, ns=row.finished.ns + effects.get(row.attempt_id.split(":")[0], 0),
    )) if row.attempt_id.endswith(":B:0") else row for row in rows["finishes"]]
    control = reg, assigned, pairs.seal_evidence(assigned, **rows, origin="fixture")
    candidate = trial(conf, **load, latency=lambda block, arm, _: (
        1000 if arm == "A" else 1000 + (noisy if int(block[-2:]) % 2 else quiet)
    ))
    result = pairs.summarize(*candidate, aa_trial=control, floor_only=True).record()
    assert result["noise_floor"]["bounds"]["tail_delta_ns"]["interval"] == [0, 0]
    assert result["noise_floor"]["by_stratum"]["noisy"]["tail_delta_ns"]["interval"] == [-100, 100]
    assert result["gain_reason"] == reason


@pytest.mark.parametrize("role", ["candidate", "control", "both"])
@pytest.mark.parametrize("effect,qualifies", [(-4, False), (-5, False), (-6, True)])
def test_v5_uses_strictest_registered_clock_resolution(role, effect, qualifies):
    conf = design(min_worthwhile_ns=0)
    candidate = trial(replace(conf, aa_resolution_ns=5 if role != "control" else None),
                      latency=lambda _, arm, __: 100 + (effect if arm == "B" else 0))
    control = trial(replace(conf, mode="aa", candidate_profile="off", aa_resolution_ns=5 if role != "candidate" else None),
                    sessions="control")
    result = pairs.summarize(*candidate, aa_trial=control, floor_only=True).record()
    assert result["tail_supports_worthwhile_gain"] is qualifies
    assert result["gain_reason"] == {
        -4: "benefit_not_resolved_above_matched_aa_floor",
        -5: "benefit_at_matched_aa_floor",
        -6: "benefit_clears_matched_aa_floor",
    }[effect]


@pytest.mark.parametrize("candidate_resolution,aa_resolution", [(5, 1), (1, 5), (1, 2)])
def test_v5_requires_matching_explicit_clock_resolutions(candidate_resolution, aa_resolution):
    conf = design(min_worthwhile_ns=0)
    candidate = trial(replace(conf, aa_resolution_ns=candidate_resolution),
                      latency=lambda _, arm, __: 90 if arm == "B" else 100)
    control = trial(replace(conf, mode="aa", candidate_profile="off", aa_resolution_ns=aa_resolution), sessions="control")
    result = pairs.summarize(*candidate, aa_trial=control, floor_only=True).record()
    assert result["resolution"] == "UNVERIFIED_CUSTODY"
    assert result["custody_issues"] == ["aa_resolution_mismatch"]
    assert not result["tail_supports_worthwhile_gain"]


@pytest.mark.parametrize("mode,late,missing,expected", [
    ("decision", 1, False, "UNDER_TARGET"), ("decision", 5, True, "UNDER_TARGET"),
    ("decision", 6, True, "UNDEFINED_EFFECT"), ("aa", 1, False, "ATTRITION_UNRESOLVED"),
])
def test_v5_baseline_censoring_uses_assigned_rank_and_aa_stays_strict(mode, late, missing, expected):
    conf = design(mode=mode, candidate_profile="off" if mode == "aa" else "boundary",
                  min_worthwhile_ns=0, min_coverage=.9)
    reg, assigned, rows = inputs(conf, offsets=(0,) * 100,
                                 latency=lambda _, arm, __: 1500 if arm == "A" else 500)
    omitted = {f":A:{slot}" for slot in range(100 - late, 100)}
    rows["finishes"] = [
        replace(row, finished=replace(row.finished, ns=row.started.ns + 2001))
        if row.attempt_id.endswith(tuple(omitted)) else row for row in rows["finishes"]
        if not (missing and row.attempt_id.endswith(tuple(omitted)))
    ]
    report = pairs.summarize(reg, assigned, pairs.seal_evidence(assigned, **rows, origin="fixture"),
                             floor_only=True).record()
    rank = report["blocks"][0]["assigned_ranks"]["p95"][0]
    assert (rank["rank"], rank["timely"], rank["value_ns"]) == (95, 100 - late, 1500 if late <= 5 else None)
    assert report["resolution"] == expected
