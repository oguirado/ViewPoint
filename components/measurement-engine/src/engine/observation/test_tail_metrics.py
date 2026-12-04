from dataclasses import replace
from fractions import Fraction
from inspect import getsource
import json

import pytest

from engine.custody.archive import Archive, ExportPolicy
from engine.observation import tail_metrics as tail
from engine.observation.stages import Coordinate, Tick
from engine.observation.tail_fixture import CLOCK, PRODUCER, SCHEMA, WORKER, decode, duration_fixture, native_row


def assert_reorder():
    clustered = tail.reduce_tail(*duration_fixture())
    spread = tail.reduce_tail(*duration_fixture((8, 2, 8, 2), arm="B"))
    assert clustered.status == spread.status == "COMPLETE"
    assert clustered.frequency == spread.frequency == Fraction(2, 4)
    assert clustered.normalized_excess == spread.normalized_excess == Fraction(6, 20)
    assert (clustered.longest_run, spread.longest_run) == (2, 1)
    assert (clustered.concentration, spread.concentration) == (Fraction(6, 10), Fraction(3, 10))
    assert [row.name for row in clustered.windows] == ["window-0"]
    assert [row.name for row in spread.windows] == ["window-0", "window-1", "window-2"]
    assert clustered.runs[0].coordinates == (Coordinate("b" * 64, 1), Coordinate("b" * 64, 2))
    assert clustered.runs[0].elapsed_ns == 16
    assert [run.elapsed_ns for run in spread.runs] == [8, 8]
    return clustered


def test_equal_count_reorder_and_same_order_sham():
    clustered = assert_reorder()
    sham = tail.reduce_tail(*duration_fixture(arm="B"))
    assert replace(sham, group=clustered.group) == clustered


def test_later_peak_and_shorter_trailing_run():
    result = tail.reduce_tail(*duration_fixture((2, 8, 8, 2, 8)))
    assert result.status == "COMPLETE"
    assert result.longest_run == 2
    assert [run.occurrences for run in result.runs] == [("slot-1", "slot-2")]
    assert result.concentration == Fraction(6, 10)
    assert [window.name for window in result.windows] == ["window-1"]


@pytest.mark.parametrize(("changes", "reason"), [
    ({"end": None}, "timestamp_missing"),
    ({"start": Tick("other-boot", 8)}, "clock_mismatch"),
    ({"start": Tick(CLOCK, 20)}, "span_outside_registered_window_or_reversed"),
])
def test_unwitnessed_duration_retains_assigned_denominator(changes, reason):
    design, rows, available = duration_fixture()
    result = tail.reduce_tail(design, (rows[0], replace(rows[1], **changes), *rows[2:]), available)
    assert result.status == "INCOMPLETE"
    assert (result.assigned, result.observed, result.observed_exceedances) == (4, 3, 1)
    assert (rows[1].occurrence, reason) in result.issues
    assert result.frequency is result.concentration is result.longest_run is result.occupancy is None


def test_boolean_misses_allow_absent_or_valid_optional_spans():
    design, rows, _ = duration_fixture()
    design = replace(design, threshold_ns=None, eligible=())
    observed = tuple(replace(row, missed_visible=i < 2) if i < 2 else
                     replace(row, start=None, end=None, missed_visible=False)
                     for i, row in enumerate(rows))
    result = tail.reduce_tail(design, observed)
    assert (result.status, result.observed, result.frequency, result.longest_run) == (
        "COMPLETE", 4, Fraction(1, 2), 2)
    assert result.runs[0].elapsed_ns == 16


@pytest.mark.parametrize("start,end,reason", [
    (Tick("other-boot", 0), Tick("other-boot", 8), "clock_mismatch"),
    (Tick(CLOCK, 15), Tick(CLOCK, 5), "span_outside_registered_window_or_reversed"),
    (Tick(CLOCK, 0), None, "timestamp_missing"),
    (Tick(CLOCK, 0), Tick(CLOCK, 21), "span_outside_registered_window_or_reversed"),
])
def test_boolean_misses_refuse_malformed_optional_spans(start, end, reason):
    design, rows, _ = duration_fixture()
    design = replace(design, threshold_ns=None, eligible=())
    observed = tuple(replace(row, start=start, end=end, missed_visible=i < 2)
                     for i, row in enumerate(rows))
    result = tail.reduce_tail(design, observed)
    assert (result.status, result.assigned, result.observed) == ("INCOMPLETE", 4, 0)
    assert result.issues == tuple((row.occurrence, reason) for row in rows)
    assert result.frequency is result.concentration is result.longest_run is None


def assert_missing_sequence(changes):
    design, rows, available = duration_fixture()
    result = tail.reduce_tail(design, (rows[0], replace(rows[1], **changes), *rows[2:]), available)
    assert result.status == "INCOMPLETE"
    assert result.longest_run is None and not result.runs
    assert (rows[1].occurrence, "worker_sequence_missing_or_mismatch") in result.issues
    assert result.frequency == Fraction(1, 2)


@pytest.mark.parametrize("changes", [{"sequence": None}, {"sequence": 7}, {"segment": "wrong"}])
def test_native_sequence_is_required_for_complete_run(changes):
    assert_missing_sequence(changes)


def test_registered_gap_and_missing_worker_cannot_be_bridged():
    design, rows, available = duration_fixture()
    schedule = tuple(replace(slot, sequence=slot.sequence + (slot.sequence > 0)) for slot in design.slots)
    shifted = tuple(replace(row, sequence=slot.sequence) for row, slot in zip(rows, schedule))
    gap = tail.reduce_tail(replace(design, slots=schedule), shifted, available)
    assert gap.longest_run is None and ("slot-0", "registered_worker_sequence_gap") in gap.issues
    missing = tail.reduce_tail(design, rows[1:], ())
    assert missing.status == "INCOMPLETE"
    assert (WORKER, "eligible_worker_time_missing") in missing.issues
    assert missing.occupancy is None and missing.observed == 3


def test_native_sequence_cannot_run_backwards_in_time():
    design, rows, available = duration_fixture()
    reversed_starts = (replace(rows[0], start=Tick(CLOCK, 2)),
                       replace(rows[1], start=Tick(CLOCK, 1)), *rows[2:])
    result = tail.reduce_tail(design, reversed_starts, available)
    assert result.status == "INCOMPLETE"
    assert (rows[1].occurrence, "worker_sequence_time_reversed") in result.issues
    assert result.longest_run is None and not result.runs


def test_an_idle_gap_withholds_elapsed_time_for_a_consecutive_run():
    design, rows, available = duration_fixture()
    gapped = (replace(rows[0], end=Tick(CLOCK, 7)),
              replace(rows[1], start=Tick(CLOCK, 9)), *rows[2:])
    result = tail.reduce_tail(design, gapped, available)
    assert (result.status, result.longest_run) == ("COMPLETE", 2)
    (run,) = result.runs
    assert run.occurrences == (rows[0].occurrence, rows[1].occurrence)
    assert run.elapsed_ns is None


def test_occupancy_unions_overlapping_spans_and_uses_eligible_worker_time():
    design, rows, available = duration_fixture()
    other = "worker-generation-5"
    start, end = Tick(CLOCK, 2), Tick(CLOCK, 7)
    registered = replace(design, workers=(WORKER, other), eligible=(*design.eligible, (other, start, end)))
    second = tail.WorkerTime(other, start, end, Coordinate("c" * 64, 2))
    overlap = (rows[0], replace(rows[1], start=Tick(CLOCK, 6)), *rows[2:])
    result = tail.reduce_tail(registered, overlap, (*available, second))
    assert result.status == "COMPLETE"
    assert (result.occupied_ns, result.eligible_ns, result.occupancy) == (20, 25, Fraction(4, 5))
    for bad in (available, (*available, second, second), (*available, replace(second, end=design.end))):
        broken = tail.reduce_tail(registered, overlap, bad)
        assert broken.status == "INCOMPLETE" and broken.occupancy is None


def test_worker_time_rejects_reuse_of_a_row_under_a_different_cut():
    design, rows, (first,) = duration_fixture()
    other = "worker-generation-5"
    start, end = Tick(CLOCK, 2), Tick(CLOCK, 7)
    design = replace(design, workers=(WORKER, other), eligible=(*design.eligible, (other, start, end)))
    second = tail.WorkerTime(other, start, end, Coordinate("c" * 64, 2))
    assert tail.reduce_tail(design, rows, (first, second)).status == "COMPLETE"
    alias = replace(second, coordinate=replace(first.coordinate, cut_id="d" * 64))
    result = tail.reduce_tail(design, rows, (first, alias))
    assert result.status == "INCOMPLETE" and result.occupancy is None
    assert (other, "unexpected_or_duplicate_worker_time") in result.issues


def test_occupied_spans_must_fit_their_workers_witnessed_intervals():
    design, rows, (availability,) = duration_fixture()
    start = Tick(CLOCK, 1)
    truncated = replace(design, eligible=((WORKER, start, design.end),))
    result = tail.reduce_tail(truncated, rows, (replace(availability, start=start),))
    assert (WORKER, "occupied_span_outside_worker_time") in result.issues
    assert result.status == "INCOMPLETE" and result.occupancy is None


@pytest.mark.parametrize("cut", ["hide", "fold", "reset"])
def test_boolean_misses_end_their_run_at_registered_visibility_cuts(cut):
    design, rows, _ = duration_fixture()
    slots = tuple(replace(slot, segment=cut if i else slot.segment) for i, slot in enumerate(design.slots))
    design = replace(design, slots=slots, threshold_ns=None, eligible=())
    observed = tuple(replace(row, segment=slot.segment, start=None, end=None, missed_visible=i < 2)
                     for i, (row, slot) in enumerate(zip(rows, slots)))
    result = tail.reduce_tail(design, observed)
    assert (result.status, result.frequency, result.longest_run) == ("COMPLETE", Fraction(1, 2), 1)
    assert result.runs[0].elapsed_ns is result.occupancy is result.normalized_excess is None
    joined_slots = tuple(replace(slot, segment=cut) for slot in slots)
    joined_rows = tuple(replace(row, segment=cut) for row in observed)
    assert tail.reduce_tail(replace(design, slots=joined_slots), joined_rows).longest_run == 2
    assert tail.reduce_tail(design, (replace(observed[0], missed_visible=None), *observed[1:])).frequency is None


@pytest.mark.parametrize("cut", ["hide", "fold", "reset"])
@pytest.mark.parametrize("sequences", [(0, 1, 2, 3), (0, 0, 1, 2), (0, 0, 0, 1)])
def test_return_to_visible_starts_a_new_episode(cut, sequences):
    design, rows, _ = duration_fixture()
    labels = ("visible", cut, "visible", "visible")
    slots = tuple(replace(slot, segment=label, sequence=sequence)
                  for slot, label, sequence in zip(design.slots, labels, sequences))
    design = replace(design, slots=slots, threshold_ns=None, eligible=())
    for last_misses, expected_runs in ((False, [("slot-0",), ("slot-2",)]),
                                        (True, [("slot-2", "slot-3")])):
        observed = tuple(replace(row, segment=slot.segment, sequence=slot.sequence,
                                 start=None, end=None, missed_visible=missed)
                         for row, slot, missed in zip(rows, slots, (True, False, True, last_misses)))
        result = tail.reduce_tail(design, observed)
        assert result.status == "COMPLETE"
        assert result.longest_run == len(expected_runs[0])
        assert [run.occurrences for run in result.runs] == expected_runs


def test_return_to_visible_preserves_worker_order_and_checks_episode_sequence():
    design, rows, available = duration_fixture()
    slots = (design.slots[0], replace(design.slots[1], segment="hide"), *design.slots[2:])
    design = replace(design, slots=slots)
    rows = (rows[0], replace(rows[1], segment="hide"), *rows[2:])
    assert tail.reduce_tail(design, rows, available).status == "COMPLETE"

    reversed_rows = (*rows[:2], replace(rows[2], start=Tick(CLOCK, 7)), rows[3])
    reversed_result = tail.reduce_tail(design, reversed_rows, available)
    assert reversed_result.status == "INCOMPLETE" and reversed_result.longest_run is None
    assert reversed_result.issues == (("slot-2", "worker_sequence_time_reversed"),)

    skipped = replace(design, slots=(*slots[:3], replace(slots[3], sequence=4)))
    skipped_rows = (*rows[:3], replace(rows[3], sequence=4))
    skipped_result = tail.reduce_tail(skipped, skipped_rows, available)
    assert skipped_result.status == "INCOMPLETE" and skipped_result.longest_run is None
    assert skipped_result.issues == (("slot-2", "registered_worker_sequence_gap"),)

    with pytest.raises(ValueError, match="invalid tail assignment roster"):
        replace(design, slots=(*slots[:3], replace(slots[3], sequence=slots[2].sequence)))


def test_another_workers_cut_does_not_split_a_visible_episode():
    design, rows, _ = duration_fixture()
    other = "worker-generation-5"
    slots = (design.slots[0], replace(design.slots[1], worker=other, segment="hide", sequence=0),
             replace(design.slots[2], sequence=1), replace(design.slots[3], sequence=2))
    design = replace(design, workers=(WORKER, other), slots=slots, threshold_ns=None, eligible=())
    observed = tuple(replace(row, worker=slot.worker, segment=slot.segment, sequence=slot.sequence,
                             start=None, end=None, missed_visible=missed)
                     for row, slot, missed in zip(rows, slots, (True, False, True, False)))
    result = tail.reduce_tail(design, observed)
    assert (result.status, result.longest_run) == ("COMPLETE", 2)
    assert [run.occurrences for run in result.runs] == [("slot-0", "slot-2")]


def test_wrong_extent_duplicate_coordinate_and_unregistered_windows_fail():
    design, rows, available = duration_fixture()
    short = replace(design, group=replace(design.group, extent="final-short"), threshold_ns=2)
    short_rows = tuple(replace(row, group=short.group) for row in rows)
    assert tail.reduce_tail(short, short_rows, available).normalized_excess == Fraction(12, 8)
    assert tail.reduce_tail(short, rows, available).status == "INCOMPLETE"
    alias = replace(rows[1], coordinate=replace(rows[0].coordinate, cut_id="d" * 64))
    result = tail.reduce_tail(design, (rows[0], alias, *rows[2:]), available)
    assert result.frequency is None and ("slot-1", "duplicate_tail_coordinate") in result.issues
    with pytest.raises(ValueError, match="registered tail windows"):
        replace(design, windows=(tail.TailWindow("unknown", ("missing",)),))


def test_sealed_entry_reopens_maxima_and_rejects_bad_binding_projection_and_partial_cut(tmp_path):
    design, events, available = duration_fixture()
    export = tmp_path / "tail.jsonl"
    native = tuple(native_row(row) for row in events)
    payload = "".join(json.dumps(row) + "\n" for row in native)
    export.write_text(payload)
    policy = ExportPolicy(export, PRODUCER, SCHEMA,
                          {key: type(value) for key, value in native[0].items()},
                          ("occurrence",), tuple(native[0]))
    archive = Archive(tmp_path / "archive", {"tail": policy},
                      max_cut_bytes=16_384, disk_reserve_bytes=1)
    cut = archive.publish_cut("tail", "generation")["cut_id"]

    def reopen(cut_id, **kwargs):
        defaults = dict(design=design, decode=decode, worker_time=available)
        return tail.replay_tail_sealed(archive, cut_id, **(defaults | kwargs))

    good = reopen(cut)
    assert good.status == "COMPLETE"
    for witness in (*good.runs, *good.windows):
        for coordinate, expected in zip(witness.coordinates, native):
            assert coordinate.cut_id == cut
            assert archive.row(coordinate.digest, coordinate.line)["row"] == expected
    archive.reindex()
    assert reopen(cut) == good
    assert reopen(cut, design=replace(design, producer="wrong")).issues[0] == (cut, "cut_binding_mismatch")
    assert reopen(cut, decode=lambda row, coordinate: events[0]).frequency is None
    assert reopen(cut, collector_overflow=True).longest_run is None
    with export.open("a") as stream:
        stream.write('{"unfinished":')
    partial = archive.publish_cut("tail", "generation", start_offset=len(payload.encode()))["cut_id"]
    assert reopen(partial).issues[0] == (partial, "cut_not_closed")


@pytest.mark.parametrize("mutant", (
    "ignore_sequence", "whole_block_window", "assume_native_sequence", "bridge_visibility_cut",
    "keep_shorter_run", "first_window_only", "reset_episode_time", "skip_boolean_span_validation",
))
def test_tail_oracles_kill_weakened_rules(monkeypatch, mutant):
    if mutant == "ignore_sequence":
        def ignore_sequence(design, events, values):
            return sum(value > 0 for value in values.values()), (), ()

        monkeypatch.setattr(tail, "_runs", ignore_sequence)
        check = assert_reorder
    elif mutant == "whole_block_window":
        def whole_block(design, values, events):
            return Fraction(sum(values.values()), len(values) * design.threshold_ns), ()

        monkeypatch.setattr(tail, "_window_peaks", whole_block)
        check = assert_reorder
    elif mutant == "assume_native_sequence":
        runs = tail._runs

        def assume_sequence(design, events, values):
            patched = {slot.occurrence: replace(events[slot.occurrence], sequence=slot.sequence)
                       for slot in design.slots}
            return runs(design, patched, values)

        monkeypatch.setattr(tail, "_runs", assume_sequence)

        def check():
            assert_missing_sequence({"sequence": None})

    elif mutant == "bridge_visibility_cut":
        def merge_by_label(slots):
            streams = {}
            for slot in slots:
                streams.setdefault((slot.worker, slot.segment), []).append(slot)
            return streams.values()

        monkeypatch.setattr(tail, "_visibility_episodes", merge_by_label)

        def check():
            test_return_to_visible_starts_a_new_episode("hide", (0, 0, 1, 2))
    else:
        original, before, after, check = {
            "keep_shorter_run": (tail._keep_run, "if not size or size < longest:", "if not size:",
                                 test_later_peak_and_shorter_trailing_run),
            "first_window_only": (tail._window_peaks, "max(score for score, _ in scores)", "scores[0][0]",
                                  test_later_peak_and_shorter_trailing_run),
            "reset_episode_time": (tail._runs, "prior_start = prior_starts.get(worker)", "prior_start = None",
                                   test_return_to_visible_preserves_worker_order_and_checks_episode_sequence),
            "skip_boolean_span_validation": (
                tail._measurements, " or row.start is not None or row.end is not None", "",
                lambda: test_boolean_misses_refuse_malformed_optional_spans(
                    Tick("other-boot", 0), Tick("other-boot", 8), "clock_mismatch")),
        }[mutant]
        source = getsource(original)
        assert source.count(before) == 1
        scope = {}
        exec(compile(source.replace(before, after), original.__code__.co_filename, "exec"), vars(tail), scope)
        monkeypatch.setattr(tail, original.__name__, scope[original.__name__])

    with pytest.raises(AssertionError):
        check()


@pytest.mark.parametrize("mutant", ("skip_reversed_start", "bridge_idle_gap"))
def test_elapsed_and_order_oracles_kill_weakened_runs(monkeypatch, mutant):
    if mutant == "skip_reversed_start":
        runs = tail._runs

        def ignore_reversal(design, events, exceeded):
            longest, witnesses, issues = runs(design, events, exceeded)
            return longest, witnesses, tuple(row for row in issues if row[1] != "worker_sequence_time_reversed")

        monkeypatch.setattr(tail, "_runs", ignore_reversal)
        check = test_native_sequence_cannot_run_backwards_in_time
    else:
        keep = tail._keep_run

        def bridge_gap(rows, witnesses, longest, design):
            size = keep(rows, witnesses, longest, design)
            if rows and len(rows) == size:
                elapsed = max(row.end.ns for row in rows) - min(row.start.ns for row in rows)
                witnesses[-1] = replace(witnesses[-1], elapsed_ns=elapsed)
            return size

        monkeypatch.setattr(tail, "_keep_run", bridge_gap)
        check = test_an_idle_gap_withholds_elapsed_time_for_a_consecutive_run
    with pytest.raises(AssertionError):
        check()
