from dataclasses import asdict, replace
import hashlib
import json

import pytest

from engine.custody.archive import Archive, ExportPolicy
from engine.movement.boundaries import (
    Boundary,
    CopyCount,
    Cut,
    Measurement,
    PhysicalCounter,
    SourceRow,
    TORO_HOLD,
    ToroAuthorization,
    Trial,
    compare,
    replay,
)


WORKLOAD = "a" * 64
PAYLOAD = "b" * 64
RESULT = "c" * 64
OBJECT = "d" * 64
PAYLOAD_BYTES = 4096
COPY = CopyCount("upload", 1, PAYLOAD_BYTES)


def trial(mode="retained_view"):
    return Trial(
        attempt=mode,
        owner="factory",
        consumer="independent-consumer",
        profile="warm-load",
        workload_digest=WORKLOAD,
        payload_digest=PAYLOAD,
        payload_bytes=PAYLOAD_BYTES,
        mode=mode,
        phase="first_use",
        expected_copies=(COPY,) if mode == "staging" else (),
    )


def cut_for(plan, *, extra_copy=False, early_release=False):
    stages = [
        ("offer", 0, dict(bytes=PAYLOAD_BYTES, payload_digest=PAYLOAD)),
        ("retain", 10, dict(bytes=PAYLOAD_BYTES, buffer_id="slot-a")),
        ("fence_request", 15, dict(fence_id="fence-a")),
    ]
    if plan.mode == "staging":
        stages.append(("copy", 20, dict(bytes=PAYLOAD_BYTES, seam="upload", buffer_id="staging-a")))
    if extra_copy:
        stages.append(("copy", 25, dict(bytes=PAYLOAD_BYTES, seam="hidden-download")))
    if early_release:
        stages.append(("release", 30, dict(buffer_id="slot-a")))
    delay = 60 if plan.mode == "staging" else 40
    stages += [
        ("fence_complete", delay, dict(fence_id="fence-a")),
        ("consume", delay + 10, dict(
            bytes=PAYLOAD_BYTES, payload_digest=PAYLOAD, result_digest=RESULT,
            consumer="independent-consumer", buffer_id="slot-a",
        )),
    ]
    if not early_release:
        stages.append(("release", delay + 20, dict(buffer_id="slot-a")))
    rows = tuple(
        Boundary(plan.attempt, seq, stage, tick, "host", SourceRow(OBJECT, seq), **extra)
        for seq, (stage, tick, extra) in enumerate(stages, 1)
    )
    return Cut(rows, 1, len(rows), closed=True, lossless=True)


def test_paired_full_payload_counts_copy_and_equivalent_completion_fence():
    staged_plan, retained_plan = trial("staging"), trial()
    staged_cut = cut_for(staged_plan)
    staged = replay(staged_plan, replace(staged_cut, rows=staged_cut.rows[::-1]))
    retained = replay(retained_plan, cut_for(retained_plan))
    assert staged.disposition == retained.disposition == "VERIFIED"
    assert staged.copies == (COPY,)
    assert retained.copies == ()
    assert staged.useful_bytes == retained.useful_bytes == PAYLOAD_BYTES
    assert staged.retained_peak_bytes == 2 * PAYLOAD_BYTES
    assert retained.retained_peak_bytes == PAYLOAD_BYTES
    assert staged.completed_fences == retained.completed_fences == 1
    assert (staged.fence_ns.value, retained.fence_ns.value) == (45, 25)
    assert (staged.total_ns.value, retained.total_ns.value) == (80, 60)
    assert staged.dram_bytes == staged.nvme_bytes == Measurement(None, "physical_counter_unavailable")
    assert retained.goodput_bytes_per_s == PAYLOAD_BYTES * 1_000_000_000 / 50
    assert retained.goodput_gib_per_s == retained.goodput_bytes_per_s / (1 << 30)

    pair = compare(staged, retained)
    assert pair.reason is None
    assert (pair.copy_bytes_saved, pair.copy_operations_saved) == (PAYLOAD_BYTES, 1)
    assert pair.retained_peak_bytes_saved == PAYLOAD_BYTES
    assert pair.retained_minus_staging_ns.value == -20
    assert pair.retained_minus_staging_ns.sources == staged.consume_ns.sources + retained.consume_ns.sources


@pytest.mark.parametrize("mode", ("staging", "retained_view"))
def test_extra_copy_is_visible_and_breaks_preregistered_copy_budget(mode):
    plan = trial(mode)
    result = replay(plan, cut_for(plan, extra_copy=True))
    expected = (CopyCount("hidden-download", 1, PAYLOAD_BYTES), *plan.expected_copies)
    assert result.copies == expected
    assert result.disposition == "INVALID"
    assert result.reasons == ("copy_budget_mismatch",)
    assert result.useful_bytes is None
    assert result.goodput_bytes_per_s is None


@pytest.mark.parametrize("position", ["before_fence", "after_fence"])
def test_release_before_fence_and_consumer_withholds_verification(position):
    plan = trial()
    result = replay(plan, cut_for(plan, early_release=position))
    assert result.disposition == "INVALID"
    assert "premature_release" in result.reasons
    assert result.useful_bytes is None
    assert result.completed_fences == 1
    assert compare(replay(trial("staging"), cut_for(trial("staging"))), result).reason == "unverified_trial"


@pytest.mark.parametrize(
    ("stage", "fault", "reason"),
    (
        ("consume", {"consumer": "factory"}, "unverified_consumption"),
        ("release", {"buffer_id": "unrelated"}, "unbound_buffer"),
    ),
)
def test_buffer_and_consumer_must_match_assigned_receipts(stage, fault, reason):
    plan = trial()
    cut = cut_for(plan)
    rows = tuple(replace(row, **fault) if row.stage == stage else row for row in cut.rows)
    result = replay(plan, replace(cut, rows=rows))
    assert result.reasons == (reason,)
    assert result.useful_bytes is None


def test_cross_clock_consume_keeps_timed_local_fence_and_exact_software_bytes():
    plan = trial("staging")
    cut = cut_for(plan)
    rows = tuple(
        replace(row, tick_ns=3, clock="device") if row.stage == "consume" else row
        for row in cut.rows
    )
    staged = replay(plan, replace(cut, rows=rows))
    retained_plan = trial()
    pair = compare(staged, replay(retained_plan, cut_for(retained_plan)))
    assert staged.disposition == "VERIFIED"
    assert staged.copies == (COPY,)
    assert staged.fence_ns.value == 45
    assert staged.consume_ns.missing_reason == "incompatible_clock_domains"
    assert staged.consume_ns.value is None
    assert staged.goodput_bytes_per_s is None
    assert pair.copy_bytes_saved == PAYLOAD_BYTES
    assert pair.retained_minus_staging_ns.value is None
    assert pair.retained_minus_staging_ns.missing_reason == "incompatible_clock_domains"


@pytest.mark.parametrize(("fault", "reason"), (
    ("loss", "collector_loss"), ("open", "open_cut"), ("tail", "sequence_gap_or_duplicate"),
    ("sequence", "sequence_gap_or_duplicate"), ("coordinate", "invalid_cut_row"),
))
def test_inexact_cut_withholds_software_totals(fault, reason):
    plan = trial()
    cut = cut_for(plan)
    match fault:
        case "loss":
            cut = replace(cut, lossless=False)
        case "open":
            cut = replace(cut, closed=False)
        case "tail":
            cut = replace(cut, rows=cut.rows[:-1])
        case "sequence":
            cut = replace(cut, rows=(replace(cut.rows[0], sequence=2), *cut.rows[1:]))
        case "coordinate":
            cut = replace(cut, rows=(replace(cut.rows[0], source=None), *cut.rows[1:]))
    result = replay(plan, cut)
    assert result.disposition == "INEXACT"
    assert reason in result.reasons
    assert result.copies is None
    assert result.completed_fences is None
    assert result.useful_bytes is None


def test_fence_receipt_requires_matching_token_and_one_completion():
    plan = trial()
    cut = cut_for(plan)
    rows = tuple(
        replace(row, fence_id="different-fence") if row.stage == "fence_complete" else row
        for row in cut.rows
    )
    result = replay(plan, replace(cut, rows=rows))
    assert result.disposition == "INVALID"
    assert result.reasons == ("unbound_completion_fence",)

    last = cut.rows[-1]
    duplicate = replace(cut.rows[3], sequence=last.sequence + 1, tick_ns=last.tick_ns + 1,
                        source=SourceRow(OBJECT, last.sequence + 1))
    result = replay(plan, replace(cut, rows=cut.rows + (duplicate,), last_sequence=duplicate.sequence))
    assert result.disposition == "INVALID"
    assert result.completed_fences == 2
    assert result.reasons == ("duplicate_stage",)


def test_pair_preserves_workload_payload_and_output_parity():
    staging = trial("staging")
    retained = trial()
    left = replay(staging, cut_for(staging))
    for changed, reason in (
        (replace(retained, phase="resident_reuse"), "incomparable_trials"),
        (replace(retained, workload_digest="0" * 64), "incomparable_trials"),
        (replace(retained, payload_digest="0" * 64), "payload_mismatch"),
    ):
        assert compare(left, replay(changed, cut_for(changed))).reason == reason
    cut = cut_for(retained)
    different_result = tuple(
        replace(row, result_digest="0" * 64) if row.stage == "consume" else row
        for row in cut.rows
    )
    pair = compare(left, replay(retained, replace(cut, rows=different_result)))
    assert pair.reason == "result_mismatch"
    assert pair.copy_bytes_saved is None


def test_physical_counts_require_unique_owner_and_interval_binding():
    plan = trial()
    cut = cut_for(plan)
    start, end = cut.rows[0].source, cut.rows[-1].source
    counter = PhysicalCounter("dram", 0, plan.owner, plan.attempt, start, end, SourceRow("0" * 64, 1))
    result = replay(plan, cut, physical=(counter,))
    assert result.dram_bytes == Measurement(0, sources=(counter.source, start, end))
    assert result.nvme_bytes.value is None
    assert replay(plan, cut, physical=(counter, counter)).dram_bytes.missing_reason == "ambiguous_physical_counter"

    for wrong in (replace(counter, owner="unrelated"), replace(counter, end=start)):
        result = replay(plan, cut, physical=(wrong,))
        assert result.dram_bytes == Measurement(None, "unattributed_physical_counter")
        assert result.useful_bytes == PAYLOAD_BYTES


def test_toro_has_explicit_park_and_exact_authorization_binding():
    plan = replace(trial(), transport="toro_physical")
    cut = cut_for(plan)
    parked = replay(plan, cut)
    assert parked.disposition == "PARKED"
    assert parked.reasons == (TORO_HOLD,)
    assert parked.useful_bytes is None
    authorization = ToroAuthorization(
        plan.attempt, plan.owner, plan.profile, plan.workload_digest, SourceRow("e" * 64, 1)
    )
    wrong = replace(authorization, attempt="other-attempt")
    assert replay(plan, cut, toro_authorization=wrong).disposition == "PARKED"
    authorized = replay(plan, cut, toro_authorization=authorization)
    assert authorized.disposition == "VERIFIED"
    assert authorized.toro_authorization_source == authorization.source
    assert authorized.dram_bytes.missing_reason == "physical_counter_unavailable"


def test_native_cut_coordinates_round_trip_through_custody(tmp_path):
    plan = trial("staging")
    cut = cut_for(plan)
    native = tmp_path / "boundaries.jsonl"
    rows = []
    for boundary in cut.rows:
        row = asdict(boundary)
        del row["source"]
        rows.append({key: value for key, value in row.items() if value is not None})
    native.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    policy = ExportPolicy(
        native, "fixture", "movement.fixture",
        fields={
            "attempt": str, "sequence": int, "stage": str, "tick_ns": int,
            "clock": str, "bytes": int, "seam": str, "fence_id": str, "buffer_id": str,
            "payload_digest": str, "result_digest": str, "consumer": str,
        },
        key_fields=("attempt", "sequence"),
        required=("stage", "tick_ns", "clock"),
    )
    store = Archive(tmp_path / "archive", {"boundaries": policy},
                    max_cut_bytes=32768, disk_reserve_bytes=1)
    store.publish_cut("boundaries", "fixture-generation")
    digest = hashlib.sha256(native.read_bytes()).hexdigest()
    store.reindex()
    restored = tuple(
        Boundary(source=SourceRow(digest, line), **store.row(digest, line)["row"])
        for line in range(1, len(rows) + 1)
    )
    result = replay(plan, replace(cut, rows=restored))
    assert result.disposition == "VERIFIED"
    assert result.copies == (COPY,)
    for coordinate in result.consume_ns.sources:
        row = store.row(coordinate.digest, coordinate.line)["row"]
        assert row["attempt"] == plan.attempt
        assert row["payload_digest"] == PAYLOAD
