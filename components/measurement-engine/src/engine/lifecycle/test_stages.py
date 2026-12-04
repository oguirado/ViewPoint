import json
from collections import defaultdict
from dataclasses import asdict, replace

import pytest

from engine.custody.archive import Archive, ExportPolicy
from engine.lifecycle.stages import (
    BOUNDARY_FIELDS,
    BOUNDARY_REQUIRED,
    NATIVE_SCHEMA,
    Assignment,
    Boundary,
    Cohort,
    Coordinate,
    Ownership,
    Span,
    reconcile,
    reconcile_cuts,
)


CAPSULE = Cohort("capsule", "reuse")
PACKAGED = Cohort("packaged_guest", "cold")
GRAPHICAL = Cohort("graphical_microvm", "warm")
COMMAND = Cohort("command_microvm", "warm")
CHECKPOINT = Cohort("checkpoint", "snapshot", "graphical_microvm")
SSH = Cohort("ssh", "reuse", reader="slow")
LOCAL = Cohort("ssh", "local", reader="normal")
RESERVATION = 4_096

# Known fixture traces with independent timer and oracle exports.
TRACES = {
    CAPSULE: ("service_ready", "verified_operation"),
    PACKAGED: ("launched", "service_ready", "fresh_frame", "verified_input"),
    GRAPHICAL: ("launched", "service_ready", "fresh_frame", "verified_input"),
    COMMAND: ("launched", "service_ready", "mark", "back", "stop"),
    CHECKPOINT: ("checkpoint_started", "checkpoint_written", "restore_started", "fresh_state", "fresh_frame"),
    SSH: ("connect_started", "connected", "request_queued", "dispatched", "returned", "verified_effect"),
    LOCAL: ("request_queued", "dispatched", "returned", "verified_effect"),
}


def plan(cohort=CAPSULE, attempt="a", **changes):
    extra = {}
    if cohort == CHECKPOINT:
        extra.update(restored_allocation=Ownership("restored", 8), checkpoint_marker="state-a")
    if cohort in (SSH, LOCAL):
        extra["operation_id"] = "operation-a"
    extra.update(changes)
    return Assignment(attempt, cohort, "owner", "oracle", "timer", Ownership("resource", 7),
                      extra.pop("reserved_bytes", RESERVATION), "image", "service", **extra)


def trace(assignment):
    stages = ("queued", "admitted", *TRACES[assignment.cohort], "finished", "retired")
    if assignment.cohort == CHECKPOINT:
        stages += ("prior_retired",)
    rows = {}
    for line, stage in enumerate(stages, 1):
        producer, fields = "owner", {}
        allocation = assignment.allocation
        if assignment.cohort == CHECKPOINT and stage in (
            "restore_started", "fresh_state", "fresh_frame", "finished", "retired",
        ):
            allocation = assignment.restored_allocation
        if stage in ("queued", "finished"):
            producer = "timer"
        if stage in ("service_ready", "fresh_frame", "fresh_state"):
            fields.update(image_id="image", service_id="service")
        if stage in ("checkpoint_written", "fresh_state"):
            fields["marker"] = "state-a"
        if stage in ("dispatched", "returned", "verified_effect"):
            fields["operation_id"] = "operation-a"
        if stage in ("finished", "returned"):
            fields["outcome"] = "completed" if stage == "finished" else "acknowledged"
        if stage in (
            "verified_operation", "verified_input", "fresh_frame", "fresh_state",
            "mark", "back", "stop", "verified_effect",
        ):
            producer = "oracle"
            fields["oracle_ok"] = True
        if stage in ("retired", "prior_retired"):
            producer = "oracle"
            fields.update(process_gone=True, lease_released=True, resources_settled=True)
        rows[stage] = Boundary(
            f"{assignment.attempt_id}-{stage}", assignment.attempt_id, stage, assignment.cohort.profile,
            producer, allocation, line * 10, "host-monotonic", Coordinate("b" * 64, "a" * 64, line),
            **fields,
        )
    return rows


def reduce_one(assignment, rows):
    return reconcile([assignment], rows.values()).attempts[assignment.attempt_id]


def test_separate_cohorts_and_independent_witness_per_scheduled_attempt():
    assignments = [plan(cohort, f"attempt-{i}") for i, cohort in enumerate(TRACES)]
    rows = [row for assignment in assignments for row in trace(assignment).values()]
    retry = plan(attempt="retry", retry_of=assignments[0].attempt_id, reserved_bytes=0)
    replay = reconcile([*assignments, retry, retry], reversed(rows))
    for assignment in assignments:
        attempt = replay.attempts[assignment.attempt_id]
        assert attempt.verified_success and attempt.settled
        assert attempt.retained_charge_bytes == 0
        assert attempt.spans["finished_to_retired"].duration_ns == 10
        assert replay.cohorts[assignment.cohort].verified == 1
    assert replay.cohorts[CAPSULE].assigned == 2
    assert replay.cohorts[CAPSULE].admitted == 1
    assert replay.cohorts[CAPSULE].outcomes == {"completed": 1, "missing": 1}
    assert replay.attempts["retry"].assignment.retry_of == assignments[0].attempt_id
    capsule = replay.attempts[assignments[0].attempt_id]
    assert capsule.spans["queued_to_finished"].duration_ns == 40
    command = replay.attempts[assignments[3].attempt_id]
    assert command.spans["mark_to_back"].duration_ns == 10
    assert command.spans["back_to_stop"].duration_ns == 10
    assert all("frame" not in span for span in command.spans)
    ssh = replay.attempts[assignments[5].attempt_id]
    assert ssh.spans["connect_started_to_connected"].duration_ns == 10
    assert ssh.spans["request_queued_to_dispatched"].duration_ns == 10
    assert ssh.spans["dispatched_to_returned"].duration_ns == 10
    local = replay.attempts[assignments[6].attempt_id]
    assert "connect_started_to_connected" not in local.spans
    assert local.spans["dispatched_to_verified_effect"].duration_ns == 20


@pytest.mark.parametrize(("resource_id", "reason"), [
    ("resource", "foreign_resource"), ("restored", "generation_regression"),
])
def test_stale_generation_and_old_retirement_cannot_verify_checkpoint(resource_id, reason):
    assignment = plan(CHECKPOINT)
    rows = trace(assignment)
    rows["fresh_state"] = replace(rows["fresh_state"], allocation=Ownership(resource_id, 7))
    rows.pop("prior_retired")
    replay = reconcile([assignment], rows.values())
    attempt = replay.attempts["a"]
    assert f"fresh_state:{reason}" in attempt.issues
    assert "prior_retired:missing_verified_retirement" in attempt.issues
    assert attempt.spans["restore_started_to_fresh_state"].duration_ns is None
    assert replay.cohorts[CHECKPOINT].assigned == 1
    assert not attempt.verified_success and not attempt.settled
    assert attempt.retained_charge_bytes == RESERVATION
    # Isolate stale generation with valid retirement of both allocations.
    rows["prior_retired"] = trace(assignment)["prior_retired"]
    attempt = reduce_one(assignment, rows)
    assert attempt.settled and not attempt.verified_success
    assert attempt.retained_charge_bytes == 0

    # The restored allocation alone cannot prove retirement of the old one.
    rows["fresh_state"] = trace(assignment)["fresh_state"]
    rows.pop("prior_retired")
    attempt = reduce_one(assignment, rows)
    assert not attempt.settled and not attempt.verified_success
    assert attempt.retained_charge_bytes == RESERVATION


def test_ambiguous_remote_return_preserves_terminal_and_unsettled_charge():
    assignment = plan(SSH)
    rows = trace(assignment)
    rows["returned"] = replace(rows["returned"], outcome="uncertain")
    rows["retired"] = replace(rows["retired"], lease_released=False)
    replay = reconcile([assignment], rows.values())
    attempt = replay.attempts["a"]
    assert replay.cohorts[SSH].assigned == 1
    assert "returned:ambiguous_remote_return" in attempt.issues
    assert "retired:unverified_retirement" in attempt.issues
    assert attempt.outcome == "completed"
    assert not attempt.verified_success and not attempt.settled
    assert attempt.retained_charge_bytes == RESERVATION
    # Complete retirement cannot resolve an uncertain return.
    rows["retired"] = trace(assignment)["retired"]
    attempt = reduce_one(assignment, rows)
    assert attempt.settled and not attempt.verified_success


@pytest.mark.parametrize("profile", [CAPSULE, PACKAGED, GRAPHICAL, COMMAND, CHECKPOINT, SSH, LOCAL])
def test_missing_retirement_alone_withholds_success_and_charge_release(profile):
    assignment = plan(profile)
    rows = trace(assignment)
    rows.pop("retired")
    replay = reconcile([assignment], rows.values())
    attempt = replay.attempts["a"]
    assert "retired:missing_verified_retirement" in attempt.issues
    assert replay.cohorts[profile].assigned == 1
    assert replay.cohorts[profile].known_retained_charge_bytes == RESERVATION
    assert not attempt.verified_success and not attempt.settled


@pytest.mark.parametrize(("stage", "fields", "reason"), [
    ("fresh_frame", {"profile": "command_microvm"}, "cohort_mismatch"),
    ("fresh_frame", {"image_id": "different"}, "image_or_service_mismatch"),
    ("verified_input", {"oracle_ok": None}, "missing_or_rejected_oracle"),
    ("verified_input", {"producer": "owner"}, "unbound_producer"),
])
def test_gui_verification_requires_bound_independent_evidence(stage, fields, reason):
    assignment = plan(GRAPHICAL)
    rows = trace(assignment)
    rows[stage] = replace(rows[stage], **fields)
    attempt = reduce_one(assignment, rows)
    assert f"{stage}:{reason}" in attempt.issues
    assert not attempt.verified_success


def test_ssh_effect_must_bind_the_scheduled_operation():
    assignment = plan(SSH)
    rows = trace(assignment)
    rows["verified_effect"] = replace(rows["verified_effect"], operation_id="foreign-operation")
    attempt = reduce_one(assignment, rows)
    assert "verified_effect:foreign_operation" in attempt.issues
    assert not attempt.verified_success


def test_clock_domains_and_unobserved_counters_keep_missing_reason():
    assignment = plan(PACKAGED)
    rows = trace(assignment)
    rows["fresh_frame"] = replace(rows["fresh_frame"], clock="guest-clock", tick_ns=5,
                                  counters=(("frame_bytes", 0, None),
                                            ("capture_cpu_ns", None, "permission_denied")))
    attempt = reduce_one(assignment, rows)
    assert attempt.verified_success
    assert attempt.spans["queued_to_finished"].duration_ns == 60
    assert attempt.spans["service_ready_to_fresh_frame"] == Span(
        None, "incomparable_clocks", (rows["service_ready"].coordinate, rows["fresh_frame"].coordinate),
    )
    assert [(counter.value, counter.unit, counter.missing_reason) for counter in attempt.counters] == [
        (0, "B", None), (None, "ns", "permission_denied"),
    ]


@pytest.mark.parametrize(("stage", "change", "issue"), [
    ("retired", {"tick_ns": 1}, "retired:reversed_ticks"),
    ("retired", {"clock": "guest-clock"}, "retired:incomparable_clocks"),
    ("finished", {"tick_ns": 29}, "settlement:unverified_terminal_order"),
])
def test_temporally_unverified_settlement_keeps_charge(stage, change, issue):
    assignment = plan()
    rows = trace(assignment)
    rows[stage] = replace(rows[stage], **change)
    attempt = reduce_one(assignment, rows)
    assert issue in attempt.issues
    assert not attempt.verified_success and not attempt.settled
    assert attempt.retained_charge_bytes == RESERVATION


def test_missing_independent_terminal_and_unknown_reservation_remain_unknown():
    assignment = plan(reserved_bytes=None)
    rows = trace(assignment)
    rows.pop("finished")
    replay = reconcile([assignment], rows.values())
    attempt = replay.attempts["a"]
    assert attempt.outcome is None and attempt.retained_charge_bytes is None
    assert not attempt.verified_success and not attempt.settled
    assert "charge:missing_reservation" in attempt.issues
    assert replay.cohorts[CAPSULE].unknown_charges == 1


def test_settled_failure_is_retained_without_verified_success():
    assignment = plan()
    rows = trace(assignment)
    rows.pop("verified_operation")
    rows["finished"] = replace(rows["finished"], outcome="failed")
    attempt = reduce_one(assignment, rows)
    assert attempt.outcome == "failed"
    assert attempt.settled and not attempt.verified_success
    assert attempt.retained_charge_bytes == 0


def test_reimport_deduplicates_but_conflicting_native_identity_removes_boundary():
    assignment = plan()
    rows = trace(assignment)
    admission = rows["admitted"]
    duplicate = replace(admission, coordinate=Coordinate("c" * 64, "b" * 64, 1))
    received = [*rows.values(), duplicate]
    replay = reconcile([assignment], received)
    assert replay.cohorts[CAPSULE].assigned == 1 and replay.cohorts[CAPSULE].verified == 1
    assert duplicate.coordinate in replay.attempts["a"].parents
    conflict = replace(duplicate, attempt_id="other")
    replay = reconcile([assignment], [*received, conflict])
    attempt = replay.attempts["a"]
    assert "admitted:conflicting_boundary" in attempt.issues
    assert not attempt.verified_success and not attempt.settled
    assert attempt.retained_charge_bytes == RESERVATION
    assert replay.unassigned == (conflict.coordinate,)


def archive_export(row):
    fields = {
        key: val for key, val in asdict(row).items()
        if key not in ("coordinate", "allocation", "counters") and val is not None
    }
    fields.update(schema=NATIVE_SCHEMA, **asdict(row.allocation))
    return (json.dumps(fields) + "\n").encode()


def test_replay_three_sealed_export_cuts_after_reindex_and_detect_unsafe_coverage(tmp_path):
    assignment = plan()
    by_producer = defaultdict(list)
    for row in trace(assignment).values():
        by_producer[row.producer].append(archive_export(row))
    exports = {
        producer: ExportPolicy(
            tmp_path / f"{producer}.jsonl", producer, NATIVE_SCHEMA, BOUNDARY_FIELDS,
            ("row_id",), BOUNDARY_REQUIRED,
        )
        for producer in by_producer
    }
    store = Archive(tmp_path / "archive", exports, max_cut_bytes=1 << 16, disk_reserve_bytes=1)
    cut_ids = []
    for producer, content in by_producer.items():
        exports[producer].path.write_bytes(b"".join(content))
        cut_ids.append(store.publish_cut(producer, "generation")["cut_id"])
    replay = reconcile_cuts(store, [assignment], [*cut_ids, cut_ids[0]])
    attempt = replay.attempts["a"]
    assert attempt.verified_success
    assert len(attempt.parents) == len(trace(assignment))
    parent = attempt.spans["queued_to_finished"].parents[1]
    assert store.row(parent.digest, parent.line)["row"]["stage"] == "finished"
    assert store.reindex()["status"] == "COMPLETE"
    assert reconcile_cuts(store, [assignment], reversed(cut_ids)) == replay

    path = exports["oracle"].path
    start_offset = path.stat().st_size
    with path.open("ab") as stream:
        stream.write(b'{"schema":')
    partial = store.publish_cut("oracle", "generation", start_offset=start_offset)["cut_id"]
    incomplete = reconcile_cuts(store, [assignment], [*cut_ids, partial])
    assert incomplete.cut_issues == {partial: ("incomplete_cut",)}
    assert incomplete.cohorts[CAPSULE].assigned == 1
    assert not incomplete.attempts["a"].verified_success
    assert incomplete.attempts["a"].retained_charge_bytes == RESERVATION


def c1_readiness_inputs(tmp_path, fault=None, *, headless=False, archive_root=None, run_id="fixture-run"):
    from hashlib import sha256

    profile = "connected_daemon" if headless else "connected_surface"
    assignment = Assignment(
        "offer-1", Cohort(profile, "cold"), "owner", "oracle", "timer", Ownership("capsule-a", 7),
        RESERVATION, "a" * 64, "core-ipc", operation_id="proposal-a",
        readiness_marker=None if headless else "view-current",
    )
    from engine.lifecycle.stages import C1_OPERATION_NS

    stages = assignment.cohort.stages + ("retired",)
    late_by = C1_OPERATION_NS - 59 if fault in ("late-effect", "shadowed-effect") else 0
    effect_stage = "ipc_verified" if headless else "verified_input"
    by_producer = defaultdict(list)
    for index, stage in enumerate(stages, start=1):
        if fault == "missing-terminal" and stage == "finished":
            continue
        tick = index * 10
        if stage in (effect_stage, "finished", "retired"):
            tick += late_by
        producer, extra = "owner", {}
        if stage in ("queued", "dispatched", "finished"):
            producer = "timer"
        if stage in ("ipc_verified", "fresh_frame", "verified_input", "retired"):
            producer = "oracle"
        if stage in ("dispatched", "ipc_verified", "verified_input"):
            extra["operation_id"] = "proposal-a"
        if stage in ("launched", "ipc_verified", "fresh_frame"):
            extra.update(image_id="a" * 64, service_id="core-ipc")
        if stage in ("ipc_verified", "fresh_frame", "verified_input"):
            extra["oracle_ok"] = True
        if stage == "fresh_frame":
            extra["marker"] = "view-old" if fault == "stale-surface" else "view-current"
        if stage == "launched" and fault == "wrong-binary":
            extra["image_id"] = "b" * 64
        if stage == "verified_input" and fault == "writer-effect":
            producer = "owner"
        if stage == "finished":
            extra["outcome"] = "failed" if fault == "failed-terminal" else "completed"
        if stage == "retired":
            extra.update(process_gone=True, lease_released=True, resources_settled=True)
        row = Boundary(f"r-{stage}", assignment.attempt_id, stage, profile, producer,
                       assignment.allocation, tick, "monotonic.fixture-boot.fixture-namespace",
                       Coordinate("a" * 64, "b" * 64, index), **extra)
        if fault == "shadowed-effect" and stage == effect_stage:
            forged = replace(row, row_id="forged-effect", operation_id="foreign-proposal", tick_ns=70)
            by_producer[producer].append(archive_export(forged))
        by_producer[producer].append(archive_export(row))
    exports = {
        producer: ExportPolicy(tmp_path / f"{producer}.jsonl", producer, NATIVE_SCHEMA,
                               BOUNDARY_FIELDS, ("row_id",), BOUNDARY_REQUIRED)
        for producer in by_producer
    }
    tmp_path.mkdir(parents=True, exist_ok=True)
    archive = Archive(archive_root or tmp_path / "archive", exports, max_cut_bytes=1 << 16, disk_reserve_bytes=1)
    cuts = []
    for producer, data in by_producer.items():
        exports[producer].path.write_bytes(b"".join(data))
        cuts.append(archive.publish_cut(producer, run_id)["cut_id"])

    root = tmp_path / "sink"
    component, run = "core.serve", run_id
    (root / component).mkdir(parents=True)
    stream = f"{component}/{run}.jsonl"
    build = "a" * 40
    base = dict(schema="vp.meas.row.v0", component=component, run_id=run, clock="monotonic", pid=42, build=build)
    corr = dict(capsule_id="capsule-a", incarnation=7, proposal_id="proposal-a")
    observed_corr = {} if fault == "uncorrelated-sink" else {"corr": corr}
    native_rows = [
        dict(kind="run_open", argv_sha256="b" * 64, config_sha256="c" * 64),
        dict(kind="span", name="fixture.reply", dur_ns=5, **observed_corr),
        dict(kind="run_close", rows=3, status="ok"),
    ]

    def encode(row):
        return json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()

    data = b"".join(encode({**base, **row, "seq": index, "t_mono_ns": (0, 40, 100)[index]}) + b"\n"
                    for index, row in enumerate(native_rows))
    (root / stream).write_bytes(data)
    manifest = encode({"status": "OPEN" if fault == "open-sink" else "CLOSED",
                       "files": {stream: {"rows": 3, "sha256": sha256(data).hexdigest()}},
                       "env": {"VP_MEAS_RUN": run}})
    (root / f"{run}.manifest.json").write_bytes(manifest)
    if fault == "changed-sink":
        (root / stream).write_bytes(data.replace(b"fixture.reply", b"fixture.other"))
    sink = {"run_id": run, "component": component, "build": build,
            "manifest_sha256": sha256(manifest).hexdigest(), "span": "fixture.reply", "corr": corr,
            "ingested_at_utc": 0}
    offer = {"occurrence": "offer-1", "clock": "monotonic.fixture-boot.fixture-namespace",
             "scheduled_ns": 10, "dispatch_ns": 20, "receipt_ns": 19 if fault == "reversed-receipt" else 45,
             "stop_ns": (len(stages) - 1) * 10 + late_by}
    from engine.safety.test_venue import c1_retirement_inputs

    retirement_spec, retirement_evidence = c1_retirement_inputs("reservation" if fault == "late-release" else None)
    retirement_spec.update(occurrence=offer["occurrence"], clock=offer["clock"], stop_ns=offer["stop_ns"],
                           allocation=asdict(assignment.allocation))
    retirement_evidence["clock"] = offer["clock"]
    for row in retirement_evidence["objects"]:
        delta = 10
        if row["id"] == "reservation-a" and fault == "late-release":
            delta = 5_000_000_001
        row["closed_ns"] = offer["stop_ns"] + delta
    return archive, assignment, cuts, root, {
        "offer": offer, "sink": sink, "retirement_spec": retirement_spec,
        "retirement_evidence": retirement_evidence,
    }


@pytest.mark.parametrize("fault", [None, "missing-terminal", "late-release"])
def test_c1_assigned_offer_through_closed_producer_reply_independent_effect_and_retirement(tmp_path, fault):
    from engine.lifecycle.stages import replay_c1_readiness
    from engine.upstream.adapters import SourceBinding

    archive, assignment, cuts, root, kwargs = c1_readiness_inputs(tmp_path, fault)
    result = replay_c1_readiness(archive, assignment, cuts, run_dir=root,
                                 binding=SourceBinding(kwargs["sink"]["build"]), **kwargs)
    receipt = result["receipt"].as_dict()
    assert (result["occurrence"], receipt["native_key"], result["receipt_arrival_ns"]) == (
        "offer-1", ["fixture-run", 1], 45)
    native = [archive.row(c.digest, c.line)["row"] for c in result["parents"]]
    effect = next(row for row in native if row["stage"] == "verified_input")
    assert (effect["producer"], effect["generation"], effect["operation_id"]) == ("oracle", 7, "proposal-a")
    if fault == "missing-terminal":
        assert result["issues"] == (("offer-1", "finished:missing_boundary"),)
        assert not result["settled"] and result["retained_charge_bytes"] == RESERVATION
        assert result["offer_to_effect_ns"] is None
    elif fault == "late-release":
        assert ("reservation-a", "late_reservation_release") in result["issues"]
        assert not result["settled"] and result["retained_charge_bytes"] == RESERVATION
    else:
        assert not result["issues"] and result["settled"] and result["retained_charge_bytes"] == 0
        assert result["offer_to_effect_ns"] == 60 and result["dispatch_to_effect_ns"] == 50


@pytest.mark.parametrize(("fault", "reason"), [
    ("stale-surface", "fresh_frame:readiness_marker_mismatch"),
    ("wrong-binary", "launched:image_or_service_mismatch"),
    ("writer-effect", "verified_input:unbound_producer"),
    ("open-sink", "sink_run_not_closed_or_stream_missing"),
    ("uncorrelated-sink", "sink_receipt_missing_or_ambiguous"),
    ("changed-sink", "sink_seal_mismatch"),
    ("failed-terminal", "readiness_terminal_not_completed"),
    ("reversed-receipt", "unverified_receipt_order"),
    ("late-effect", "readiness_outside_horizon"),
    ("shadowed-effect", "readiness_outside_horizon"),
    ("foreign-schedule", "schedule_boundary_mismatch"),
    ("foreign-clock", "unproved_common_clock"),
])
def test_c1_readiness_faults_withhold_credit_and_localize(tmp_path, fault, reason):
    from engine.lifecycle.stages import replay_c1_readiness
    from engine.upstream.adapters import SourceBinding

    archive, assignment, cuts, root, kwargs = c1_readiness_inputs(tmp_path, fault)
    if fault == "foreign-schedule":
        kwargs["offer"]["scheduled_ns"] += 1
    elif fault == "foreign-clock":
        kwargs["offer"]["clock"] = "monotonic.other-boot.fixture-namespace"
    result = replay_c1_readiness(archive, assignment, cuts, run_dir=root,
                                 binding=SourceBinding(kwargs["sink"]["build"]), **kwargs)
    assert ("offer-1", reason) in result["issues"]
    assert result["offer_to_effect_ns"] is None


def test_c1_headless_uses_independent_ipc_without_a_frame(tmp_path):
    from engine.lifecycle.stages import replay_c1_readiness
    from engine.upstream.adapters import SourceBinding

    archive, assignment, cuts, root, kwargs = c1_readiness_inputs(tmp_path, headless=True)
    result = replay_c1_readiness(archive, assignment, cuts, run_dir=root,
                                 binding=SourceBinding(kwargs["sink"]["build"]), **kwargs)
    assert not result["issues"] and result["settled"] and result["offer_to_effect_ns"] == 40


def c1_journal_inputs(fault=None):
    from engine.lifecycle.stages import c1_journal_row

    genesis = "a" * 64
    first = c1_journal_row(0, "write-a", "b" * 64, genesis)
    second = c1_journal_row(1, "write-b", "c" * 64, first["digest"])
    tail = c1_journal_row(2, "write-tail", "d" * 64, second["digest"])
    spec = {"journal_id": "journal-a", "checkpoint_id": "checkpoint-a", "genesis": genesis,
            "anchor": {key: second[key] for key in ("sequence", "digest")},
            "clock": "fixture-journal-clock", "reopen_request_ns": 100,
            "assigned": [{"occurrence": row["occurrence"], "offered_ns": row["sequence"] * 10}
                         for row in (first, second, tail)],
            "acknowledged": [{key: row[key] for key in ("occurrence", "sequence", "digest")}
                             | {"ack_ns": row["sequence"] * 10 + 5, "flush_path": path}
                             for row, path in zip((first, second), ("non_frame", "flush_sync"))],
            "internal_occurrences": []}
    rows, remainder = (first, second, tail), b""
    checkpoint = {"id": "checkpoint-a", "members": [first["digest"], second["digest"]]}
    rolled_back = ["write-tail"]
    if fault == "omitted":
        rows, checkpoint["members"], rolled_back = (first,), [first["digest"]], []
    elif fault == "torn":
        rows, remainder = (first, second), b'{"sequence":2'
    elif fault == "changed":
        rows = (first, c1_journal_row(1, "write-b", "e" * 64, first["digest"]))
        rolled_back = []
    elif fault == "unreconciled-tail":
        rolled_back = []
    raw = b"".join(json.dumps(row, sort_keys=True).encode() + b"\n" for row in rows) + remainder
    return spec, {"archive_hex": raw.hex(), "checkpoint": checkpoint, "rolled_back": rolled_back,
                  "clock": spec["clock"], "verified_recovery_ns": 140}


@pytest.mark.parametrize(("fault", "subject", "reason", "recovered"), [
    ("omitted", "write-b", "omitted_acknowledged_row", False),
    ("torn", "journal-a:2", "torn_commit", True),
    ("changed", "write-b", "changed_acknowledged_row", False),
    ("unreconciled-tail", "journal-a", "unacknowledged_tail_not_reconciled", False),
])
def test_c1_journal_discriminates_integrity_recovery_and_ack_completeness(fault, subject, reason, recovered):
    from engine.lifecycle.stages import replay_c1_journal

    healthy = replay_c1_journal(*c1_journal_inputs())
    assert healthy["strict"] and healthy["recovered"]
    assert healthy["reopened"] == ("write-a", "write-b") and healthy["rolled_back"] == ("write-tail",)
    assert healthy["offer_to_ack_ns"] == (("write-a", 5), ("write-b", 5))
    assert healthy["reopen_to_verified_recovery_ns"] == 40
    result = replay_c1_journal(*c1_journal_inputs(fault))
    assert not result["strict"] and result["recovered"] is recovered
    assert (subject, reason) in result["issues"]
    assert result["offer_to_ack_ns"] == (healthy["offer_to_ack_ns"] if recovered else ())


def c1_reconnect_inputs(size=16, fault=None):
    from engine.lifecycle.stages import C1_DRAIN_NS, C1_OPERATION_NS

    clock = "monotonic.fixture-boot.fixture-namespace"
    offers, rows = [], []
    for i in range(size):
        offer = {"occurrence": f"reconnect-{i}", "peer": f"peer-{i}", "nonce": f"nonce-{i}",
                 "old_socket": f"old-socket-{i}", "old_authority": f"old-auth-{i}",
                 "generation": 2, "authority_epoch": f"new-auth-{i}", "challenge": f"challenge-{i}",
                 "effect_sha256": "a" * 64, "offered_ns": 10, "disconnect_ns": 8}
        offers.append(offer)
        rows.append({"occurrence": offer["occurrence"], "status": "verified", "clock": clock,
                     "effect": {key: offer[key] for key in ("peer", "generation", "authority_epoch",
                                                          "challenge", "effect_sha256")},
                     "nonce": offer["nonce"], "sequence": 0, "new_socket": f"new-socket-{i}",
                     "new_authority": offer["authority_epoch"], "verified_ns": 30,
                     "retired_socket": offer["old_socket"], "retired_authority": offer["old_authority"],
                     "old_fd_gone": True, "retired_ns": 12})
    spec = {"clock": clock, "peers": offers, "spent_nonces": [], "incumbent_peers": []}
    if fault == "nonce":
        spec["spent_nonces"].append("nonce-0")
    elif fault == "duplicate":
        spec["incumbent_peers"].append("peer-0")
    elif fault == "old-fd":
        rows[0]["old_fd_gone"] = False
    elif fault in ("refusal", "late-refusal"):
        spec["spent_nonces"].append("nonce-0")
        receipt = 30 if fault == "refusal" else offers[0]["offered_ns"] + C1_OPERATION_NS + 1
        rows[0].update(status="refused", effect=None, new_socket=None, new_authority=None, receipt_ns=receipt)
    elif fault == "stale-effect":
        rows[0]["effect"]["generation"] = 1
    elif fault == "late-effect":
        rows[0]["verified_ns"] = offers[0]["offered_ns"] + C1_OPERATION_NS + 1
    elif fault == "late-drain":
        rows[0]["retired_ns"] = offers[0]["disconnect_ns"] + C1_DRAIN_NS + 1
    elif fault == "nonzero-sequence":
        rows[0]["sequence"] = 1
    elif fault == "reused-socket":
        rows[1]["new_socket"] = rows[0]["new_socket"]
    return spec, {"peers": rows}


@pytest.mark.parametrize("size", [1, 4, 16])
def test_c1_reconnect_registered_peer_scales(size):
    from engine.lifecycle.stages import replay_c1_reconnect

    result = replay_c1_reconnect(*c1_reconnect_inputs(size))
    assert not result["issues"]
    assert len(result["latencies"]) == size
    assert set(result["dispositions"].values()) == {"verified"}


@pytest.mark.parametrize(("fault", "subject", "reason"), [
    ("nonce", "reconnect-0", "reused_nonce"), ("duplicate", "reconnect-0", "duplicate_live_peer"),
    ("old-fd", "old-socket-0", "old_connection_not_retired"),
    ("stale-effect", "reconnect-0", "unbound_reconnect_effect"),
    ("late-effect", "reconnect-0", "reconnect_effect_outside_horizon"),
    ("late-drain", "old-socket-0", "old_connection_not_retired"),
    ("late-refusal", "reconnect-0", "reused_nonce"),
    ("nonzero-sequence", "reconnect-0", "unbound_reconnect_effect"),
    ("reused-socket", "reconnect-1", "unbound_reconnect_effect"),
])
def test_c1_reconnect_rejects_stale_effect_and_leaking_authority(fault, subject, reason):
    from engine.lifecycle.stages import replay_c1_reconnect

    result = replay_c1_reconnect(*c1_reconnect_inputs(fault=fault))
    assert result["issues"] == ((subject, reason),)
    occurrence = "reconnect-1" if fault == "reused-socket" else "reconnect-0"
    assert result["dispositions"][occurrence] == "outcome_unknown"
    assert result["latencies"] == ()


def test_c1_reconnect_can_account_for_a_clean_refusal():
    from engine.lifecycle.stages import replay_c1_reconnect

    result = replay_c1_reconnect(*c1_reconnect_inputs(fault="refusal"))
    assert not result["issues"]
    assert result["dispositions"]["reconnect-0"] == "reused_nonce"
    assert len(result["latencies"]) == 15


def c1_rewind_inputs(fault=None):
    from engine.custody.archive import _digest, _json

    journal, reopened = c1_journal_inputs()
    state = {"fixture_counter": 9}
    old = {"resource": "capsule-a", "generation": 7, "authority_epoch": "old-epoch",
           "owned_resources": ["old-fd", "old-reservation"]}
    target = {"resource": "capsule-a", "generation": 8, "authority_epoch": "new-epoch",
              "owned_resources": ["new-fd", "new-reservation"]}
    checkpoint = {"id": journal["checkpoint_id"], "member_sha256": journal["anchor"]["digest"],
                  "state_sha256": _digest(_json(state))}
    spec = {"occurrence": "rewind-command", "clock": "fixture-clock", "old": old, "target": target,
            "checkpoint": checkpoint, "journal": journal, "challenge": "post-restore",
            "effect_sha256": "f" * 64, "checkpoint_offer_ns": 10, "restore_request_ns": 30, "stop_ns": 80}
    command = {"occurrence": "rewind-command", "binding": old if fault == "stale" else target,
               "challenge": "post-restore", "effect_sha256": "f" * 64,
               "state_sha256": checkpoint["state_sha256"], "verified_ns": 70}
    retirement = [{key: row[key] for key in ("resource", "generation", "authority_epoch")}
                  | {"closed_resources": row["owned_resources"], "retired_ns": when}
                  for row, when in ((old, 35), (target, 90))]
    evidence = {"command": None if fault == "missing" else command, "clock": "fixture-clock",
                "checkpoint": checkpoint, "journal": reopened, "restored_ns": 45,
                "restored_state": {"fixture_counter": 12} if fault == "wrong-state" else state,
                "checkpoint_verified_ns": 20, "retirement": retirement}
    if fault == "leak":
        retirement[0]["closed_resources"] = ["old-fd"]
    elif fault == "late-effect":
        from engine.lifecycle.stages import C1_OPERATION_NS
        command["verified_ns"] = spec["checkpoint_offer_ns"] + C1_OPERATION_NS + 1
        spec["stop_ns"] = command["verified_ns"]
        retirement[1]["retired_ns"] = spec["stop_ns"]
    elif fault == "late-drain":
        from engine.lifecycle.stages import C1_DRAIN_NS
        retirement[0]["retired_ns"] = spec["restore_request_ns"] + C1_DRAIN_NS + 1
    elif fault == "after-stop":
        command["verified_ns"] = spec["stop_ns"] + 1
    elif fault == "earlier-member":
        checkpoint["member_sha256"] = reopened["checkpoint"]["members"][0]
    elif fault == "unassigned-release":
        retirement.append(dict(retirement[0], authority_epoch="foreign-epoch"))
    return spec, evidence


@pytest.mark.parametrize(("fault", "subject", "reason"), [
    ("stale", "rewind-command", "stale_generation_command"),
    ("missing", "rewind-command", "missing_current_command_terminal"),
    ("wrong-state", "checkpoint-a", "checkpoint_state_or_membership_mismatch"),
    ("leak", "capsule-a", "rewind_retirement_unverified"),
    ("late-effect", "rewind-command", "unverified_rewind_order"),
    ("late-drain", "capsule-a", "rewind_retirement_unverified"),
    ("after-stop", "rewind-command", "effect_after_stop"),
    ("earlier-member", "checkpoint-a", "checkpoint_state_or_membership_mismatch"),
    ("unassigned-release", "foreign-epoch", "unassigned_rewind_retirement"),
])
def test_c1_rewind_preserves_unknown_and_names_affected_evidence(fault, subject, reason):
    from engine.lifecycle.stages import replay_c1_rewind

    healthy = replay_c1_rewind(*c1_rewind_inputs())
    assert healthy == {"issues": (), "disposition": "verified",
                       "checkpoint_to_effect_ns": 60, "restore_to_effect_ns": 40}
    result = replay_c1_rewind(*c1_rewind_inputs(fault))
    assert (subject, reason) in result["issues"]
    assert result["disposition"] == "outcome_unknown" and result["checkpoint_to_effect_ns"] is None


def test_c1_closed_fixture_conforms_and_the_replay_keeps_sink_bytes(tmp_path):
    import runpy
    from pathlib import Path

    from engine.lifecycle.stages import replay_c1_readiness
    from engine.upstream.adapters import SourceBinding

    archive, assignment, cuts, root, kwargs = c1_readiness_inputs(tmp_path)
    checker = runpy.run_path(str(Path(__file__).resolve().parents[3] / "tools" / "sink_check.py"))
    findings = []
    checker["check_run"](root, None, findings)
    assert findings == []

    paths = sorted(path for path in root.glob("**/*") if path.is_file())
    expected = [path.read_bytes() for path in paths]
    output = replay_c1_readiness(archive, assignment, cuts, run_dir=root,
                                 binding=SourceBinding(kwargs["sink"]["build"]), **kwargs)
    assert output["settled"] and output["receipt"] is not None
    assert [path.read_bytes() for path in paths] == expected


@pytest.mark.parametrize(("fault", "reason"), [
    ("combined", "HOME_PATH"), ("pid", "ROW_VALUE"), ("derived", "DERIVED_FIELD"),
    ("env", "MANIFEST_ENV"), ("corr", "CORR_KEY"), ("lane", "CORR_LANE"), ("hash", "ROW_HASH"),
    ("canonical", "JSON_NONCANONICAL"), ("counter", "COUNTER_DECREASE"),
    ("registration", "sink_assignment_mismatch"),
    ("registration-build", "sink_build_binding_mismatch"),
    ("row-build", "sink_source_binding_mismatch"),
])
def test_c1_readiness_rejects_resealed_nonconforming_sink(tmp_path, fault, reason):
    from hashlib import sha256

    from engine.lifecycle.stages import replay_c1_readiness
    from engine.upstream.adapters import SourceBinding

    archive, assignment, cuts, root, kwargs = c1_readiness_inputs(tmp_path)
    sink = kwargs["sink"]
    binding = SourceBinding(sink["build"])
    leaf = f'{sink["component"]}/{sink["run_id"]}.jsonl'
    stream, manifest_path = root / leaf, root / f'{sink["run_id"]}.manifest.json'
    rows = [json.loads(row) for row in stream.read_bytes().splitlines()]
    manifest = json.loads(manifest_path.read_bytes())
    if fault in ("combined", "pid"):
        rows[0]["pid"] = 0
    if fault in ("combined", "derived"):
        rows[1]["p95"] = 99
    if fault == "corr":
        rows[1]["corr"]["bogus_key"] = "foreign"
    if fault == "combined":
        rows.insert(2, dict(rows[1], name="fixture.other", corr={"bogus_key": "/home/example/private"}))
        rows[-1]["rows"] = len(rows)
        manifest["env"] = {"NOT_VP": "/home/example/private"}
    if fault == "env":
        manifest["env"] = {"NOT_VP": "foreign"}
    if fault == "lane":
        rows[1]["corr"]["lane"] = "foreign"
    if fault == "hash":
        rows[0]["argv_sha256"] = "short"
    if fault == "counter":
        base = {key: value for key, value in rows[0].items() if key not in ("argv_sha256", "config_sha256")}
        rows[2:2] = [dict(base, kind="counter", name="requests", value=value, t_mono_ns=50)
                     for value in (2, 1)]
        rows[-1]["rows"] = len(rows)
    if fault == "registration":
        sink["corr"]["unexpected"] = "foreign"
    elif fault == "registration-build":
        sink["build"] = "b" * 40
    elif fault == "row-build":
        rows[1]["build"] = "b" * 40
    separator = ", " if fault == "canonical" else ","
    data = b"".join(json.dumps(dict(row, seq=index), sort_keys=True, separators=(separator, ":")).encode() + b"\n"
                    for index, row in enumerate(rows))
    stream.write_bytes(data)
    manifest["files"][leaf] = {"sha256": sha256(data).hexdigest(), "rows": len(rows)}
    blob = json.dumps(manifest).encode()
    manifest_path.write_bytes(blob)
    sink["manifest_sha256"] = sha256(blob).hexdigest()

    replay = replay_c1_readiness(archive, assignment, cuts, run_dir=root, binding=binding, **kwargs)
    assert ("offer-1", reason) in replay["issues"]
    assert replay["receipt"] is None and replay["offer_to_effect_ns"] is None


@pytest.mark.parametrize(("fault", "issue"), [
    ("reordered-ack", ("journal-a", "acknowledgement_order_mismatch")),
    ("late-ack", ("write-a", "invalid_acknowledgement_witness")),
    ("late-recovery", ("journal-a", "unverified_recovery_timing")),
    ("early-anchor", ("journal-a", "anchor_acknowledgement_cut_mismatch")),
    ("no-unacknowledged", ("journal-a:2", "torn_commit")),
    ("unaccounted-torn", ("journal-a:2", "torn_commit")),
    ("omitted", ("checkpoint-a", "checkpoint_membership_mismatch")),
    ("non-integer-anchor", ("checkpoint-a", "checkpoint_membership_mismatch")),
    ("unregistered-tail", ("write-tail", "unregistered_journal_row")),
])
def test_c1_journal_recovery_binds_timing_membership_and_torn_tail(fault, issue):
    from engine.lifecycle.stages import C1_OPERATION_NS, replay_c1_journal

    variant = "torn" if fault in ("no-unacknowledged", "unaccounted-torn") else fault
    spec, evidence = c1_journal_inputs(variant)
    if fault == "reordered-ack":
        spec["acknowledged"].reverse()
    elif fault == "late-ack":
        spec["acknowledged"][0]["ack_ns"] = C1_OPERATION_NS + 1
        spec["reopen_request_ns"] = C1_OPERATION_NS + 100
        evidence["verified_recovery_ns"] = spec["reopen_request_ns"]
    elif fault == "late-recovery":
        evidence["verified_recovery_ns"] = spec["reopen_request_ns"] + C1_OPERATION_NS + 1
    elif fault == "early-anchor":
        members = evidence["checkpoint"]["members"]
        spec["anchor"] = {"sequence": 0, "digest": members[0]}
        evidence["checkpoint"]["members"] = members[:1]
        evidence["rolled_back"] = ["write-b", "write-tail"]
    elif fault in ("no-unacknowledged", "unregistered-tail"):
        spec["assigned"].pop()
        evidence["rolled_back"] = []
    elif fault == "unaccounted-torn":
        evidence["rolled_back"] = []
    elif fault == "non-integer-anchor":
        spec["anchor"]["sequence"] = "1"
    result = replay_c1_journal(spec, evidence)
    assert issue in result["issues"] and not result["recovered"]
    assert result["offer_to_ack_ns"] == ()


@pytest.mark.parametrize("fault", ["prior-authority", "duplicate-authority", "spent-on-fault", "spent-on-missing"])
def test_c1_reconnect_cannot_reuse_burst_authority_or_offered_nonce(fault):
    from engine.lifecycle.stages import replay_c1_reconnect

    spec, evidence = c1_reconnect_inputs(size=4)
    if fault in ("prior-authority", "duplicate-authority"):
        key = "old_authority" if fault == "prior-authority" else "authority_epoch"
        authority = spec["peers"][0][key]
        spec["peers"][1]["authority_epoch"] = authority
        evidence["peers"][1]["new_authority"] = authority
        evidence["peers"][1]["effect"]["authority_epoch"] = authority
        reason = "unbound_reconnect_effect"
    else:
        nonce = spec["peers"][0]["nonce"]
        spec["peers"][1]["nonce"] = evidence["peers"][1]["nonce"] = nonce
        if fault == "spent-on-fault":
            evidence["peers"][0]["effect"]["generation"] = 0
        else:
            evidence["peers"].pop(0)
        reason = "reused_nonce"
    result = replay_c1_reconnect(spec, evidence)
    assert ("reconnect-1", reason) in result["issues"]
    assert result["dispositions"]["reconnect-1"] == "outcome_unknown" and result["latencies"] == ()


@pytest.mark.parametrize("rolled_back", ["write-tail", "foreign-write"])
def test_c1_journal_unterminated_row_matches_rolled_back_occurrence(rolled_back):
    from engine.lifecycle.stages import replay_c1_journal

    spec, evidence = c1_journal_inputs()
    spec["internal_occurrences"] = ["foreign-write"]
    evidence["archive_hex"] = bytes.fromhex(evidence["archive_hex"])[:-1].hex()
    evidence["rolled_back"] = [rolled_back]
    replay = replay_c1_journal(spec, evidence)
    assert ("journal-a:2", "torn_commit") in replay["issues"]
    assert not replay["strict"] and replay["recovered"] is (rolled_back == "write-tail")


@pytest.mark.parametrize("fault", ["occurrence", "clock", "stop", "allocation", "charge", "drain", "before-effect"])
def test_c1_readiness_binds_retirement_to_verified_effect(tmp_path, fault):
    from engine.safety.venue import replay_c1_retirement
    from engine.upstream.adapters import SourceBinding
    from engine.lifecycle.stages import replay_c1_readiness

    archive, assignment, cuts, root, inputs = c1_readiness_inputs(tmp_path)
    spec, raw = inputs["retirement_spec"], inputs["retirement_evidence"]
    if fault == "occurrence":
        spec["occurrence"] = "foreign-offer"
    elif fault == "clock":
        spec["clock"] = raw["clock"] = "foreign-clock"
    elif fault == "stop":
        spec["stop_ns"] += 1
        for row in raw["objects"]:
            row["closed_ns"] += 1
    elif fault == "allocation":
        spec["allocation"]["generation"] += 1
    elif fault == "charge":
        spec["objects"][-1]["reserved_bytes"] = raw["objects"][-1]["released_bytes"] = 4097
    elif fault == "drain":
        raw["objects"][-1]["closed_ns"] += 1
    else:
        inputs["offer"]["stop_ns"] = spec["stop_ns"] = 69

    assert replay_c1_retirement(spec, raw)["issues"] == ()
    result = replay_c1_readiness(archive, assignment, cuts, run_dir=root,
                                 binding=SourceBinding(inputs["sink"]["build"]), **inputs)
    assert ("capsule-a", "retirement_outside_horizon") in result["issues"]
    assert not result["settled"] and result["retained_charge_bytes"] == assignment.reserved_bytes
    assert result["offer_to_effect_ns"] is None and result["dispatch_to_effect_ns"] is None


@pytest.mark.parametrize("fault", ["root-extra", "root-symlink", "component-extra"])
def test_c1_closed_sink_rejects_unmanifested_entries(tmp_path, fault):
    from engine.custody.archive import ArchiveError
    from engine.lifecycle.stages import read_c1_receipt
    from engine.upstream.adapters import SourceBinding

    _, _, _, root, inputs = c1_readiness_inputs(tmp_path)
    sink = inputs["sink"]
    if fault == "root-symlink":
        (root / "alias").symlink_to(root / sink["component"], target_is_directory=True)
    else:
        parent = root / sink["component"] if fault == "component-extra" else root
        (parent / "extra.jsonl").touch()
    issue = None
    try:
        read_c1_receipt(root, registration=sink, binding=SourceBinding(sink["build"]))
    except ArchiveError as exc:
        issue = str(exc)
    assert issue == "MANIFEST_FILES"


@pytest.mark.parametrize("fault", ["late-effect", "nonzero-sequence", "missing", "old-fd", "refusal"])
def test_c1_reconnect_burst_excludes_unresolved_peer_and_socket(fault):
    from engine.lifecycle.stages import replay_c1_reconnect

    spec, evidence = c1_reconnect_inputs(size=4, fault=fault)
    if fault in ("late-effect", "nonzero-sequence"):
        evidence["peers"][1]["new_socket"] = evidence["peers"][0]["new_socket"]
        reason = "unbound_reconnect_effect"
    else:
        spec["peers"][1]["peer"] = evidence["peers"][1]["effect"]["peer"] = "peer-0"
        reason = "duplicate_live_peer"
        if fault == "missing":
            evidence["peers"].pop(0)
    result = replay_c1_reconnect(spec, evidence)
    if fault == "refusal":
        assert result["issues"] == () and result["dispositions"]["reconnect-1"] == "verified"
    else:
        assert ("reconnect-1", reason) in result["issues"]
        assert result["dispositions"]["reconnect-1"] == "outcome_unknown"


def test_c1_reconnect_rejects_unassigned_observation():
    from engine.lifecycle.stages import replay_c1_reconnect

    spec, evidence = c1_reconnect_inputs(size=1)
    evidence["peers"].append(dict(evidence["peers"][0], occurrence="foreign-reconnect"))
    result = replay_c1_reconnect(spec, evidence)
    assert result["issues"] == (("foreign-reconnect", "unassigned_reconnect"),)
    assert result["latencies"] == ()


def test_c1_rewind_localizes_shared_resource_retirement_once():
    from engine.lifecycle.stages import replay_c1_rewind

    spec, evidence = c1_rewind_inputs()
    evidence["retirement"].clear()
    result = replay_c1_rewind(spec, evidence)
    assert result["issues"] == (("capsule-a", "rewind_retirement_unverified"),)
    assert result["disposition"] == "outcome_unknown"
