"""Exercise the custody projection with recorder bytes and the trial consumer."""

from dataclasses import replace
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace

import pytest

from engine.custody import capture
from engine.custody.archive import ArchiveError, ExportPolicy
from engine.integration.test_integrated_engine import go_capture, native_cuts
from engine.report import test_decision as report_fixtures
from engine.report.test_decision import ORACLE, QUESTION, SCOPE, Store
from engine.trials import pairs


GO_REPLAY = """
package main

import (
    "encoding/json"
    "log"
    "os"
    "path/filepath"

    "viewpoint/engine/capture"
)

func check(err error) {
    if err != nil {
        log.Fatal(err)
    }
}

func main() {
    modes := []struct {
        name string
        sample []bool
        exclude bool
    }{
        {"complete", []bool{true, true}, false},
        {"sampled", []bool{false, true}, false},
        {"overflow", []bool{true, true, true}, false},
        {"sealed", []bool{true, true}, true},
        {"sealed_only", nil, true},
        {"unsampled", []bool{false}, false},
    }
    for index, mode := range modes {
        producer := uint64(index + 1)
        terminal := capture.Terminal{
            Producer: producer, Attempt: 1, ClockDomain: 7,
            StartNS: 10, FinishNS: 20, Disposition: capture.Completed,
        }
        recorder, err := capture.NewRecorder(producer, 2)
        check(err)
        window := capture.SequenceWindow{First: 1, Last: uint64(len(mode.sample))}
        for index, selected := range mode.sample {
            recorder.Offer(capture.Boundary{
                Attempt: terminal.Attempt, Sequence: uint64(index+1),
                TickNS: terminal.StartNS, ClockDomain: terminal.ClockDomain, Stage: 1,
            }, selected)
        }
        recorder.Seal()
        if mode.exclude {
            window.Last++
            if recorder.Offer(capture.Boundary{Sequence: window.Last}, true) != capture.Sealed {
                log.Fatal("post-seal offer unexpectedly accepted")
            }
            window.SealedSequences = []uint64{window.Last}
        }
        rows := make([]capture.Record, len(mode.sample))
        rows = rows[:recorder.Drain(rows)]
        counts := recorder.Reconcile(rows, window).Counts
        cut, err := os.Create(filepath.Join(os.Args[1], mode.name+"-cut.jsonl"))
        check(err)
        check(capture.WriteCut(cut, capture.Cut{
            Producer: producer, Counts: counts, Window: window, Rows: rows,
        }))
        check(cut.Close())
        journal, err := os.Create(filepath.Join(os.Args[1], mode.name+"-terminal.jsonl"))
        check(err)
        check(capture.AppendTerminal(journal, terminal))
        check(journal.Close())
        check(json.NewEncoder(os.Stdout).Encode(capture.ReplayCutWithTerminals(
            producer, counts, rows, window, []capture.Terminal{terminal},
        )))
    }
}
"""


def _replay(archive, binding):
    return capture.read_replay(archive, binding, collector="capture", witness="outer")


def _joined_rows(archive, binding):
    coordinates = []
    for cut_id in (binding.capture_cut, binding.terminal_cut):
        for entry in archive.read_cut(cut_id)["rows"]:
            coordinate = entry["coordinate"]
            joined = archive.row(coordinate["digest"], coordinate["line"])
            assert joined["row"] == entry["row"]
            assert joined["coordinates"] == [coordinate]
            coordinates.append(coordinate)
    return coordinates


def test_complete_sampled_and_loss_coordinates(tmp_path):
    source = tmp_path / "replay_fixture.go"
    source.write_text(GO_REPLAY, encoding="utf-8")
    native = subprocess.run(
        ["go", "run", source, tmp_path],
        cwd=Path(__file__).resolve().parents[1] / "capture",
        check=True, capture_output=True, text=True,
    )
    expected = {
        "complete": (2, "COMPLETE", True, True),
        "sampled": (2, "COMPLETE", True, False),
        "overflow": (3, "OVERFLOW", False, False),
        "sealed": (3, "COMPLETE", True, False),
        "sealed_only": (1, "NO_SAMPLED_RECORDS", False, False),
        "unsampled": (1, "NO_SAMPLED_RECORDS", False, False),
    }
    store = Store(tmp_path)
    bindings = []
    cases = zip(expected.items(), native.stdout.splitlines(), strict=True)
    for producer, ((name, (last, disposition, sampled, exact)), result) in enumerate(cases, 1):
        optional, mandatory = f"{name}-cut", f"{name}-terminal"
        store.policies[optional] = capture.export_policy(tmp_path / f"{optional}.jsonl",
                                                        "capture", capture.CUT_SCHEMA)
        store.policies[mandatory] = capture.export_policy(tmp_path / f"{mandatory}.jsonl",
                                                         "outer", capture.TERMINAL_SCHEMA)
        archive = store.archive
        cut = archive.publish_cut(optional, "export")
        terminal = archive.publish_cut(mandatory, "export", mandatory=True)
        binding = capture.CaptureBinding(cut["cut_id"], terminal["cut_id"], optional, mandatory,
                                         "export", producer, 7, 1, last, {"a": 1})
        expected_status = {"disposition": disposition, "sampled_attribution": sampled,
                           "exact_attribution": exact}
        go_replay = json.loads(result)
        assert {field: go_replay[field] for field in expected_status} == expected_status
        assert _replay(archive, binding) == expected_status
        terminals = capture.read_terminals(archive, binding, witness="outer")
        counts, boundaries = capture.read_capture(archive, binding, terminals, collector="capture")
        assert counts == {field: go_replay[field] for field in capture.COUNTS}
        assert boundaries == [
            entry["row"]["boundary"] for entry in archive.read_cut(binding.capture_cut)["rows"]
            if entry["row"]["kind"] == "record"
        ]
        bindings.append((binding, expected_status, _joined_rows(archive, binding)))

    archive = store.archive
    archive.index.unlink()
    assert archive.reindex() == {"status": "COMPLETE", "cuts": 2 * len(expected), "issues": []}
    for binding, status, coordinates in bindings:
        assert _replay(archive, binding) == status
        assert _joined_rows(archive, binding) == coordinates


def test_missing_terminal_withholds_verification(tmp_path, go_capture):
    store = Store(tmp_path)
    valid = native_cuts(go_capture)
    missing = native_cuts(go_capture, "missing")

    def fixture(store, name, rows):
        good = valid(store, f"{name}-control", rows)
        bad = missing(store, name, rows)
        # The first OFF cut has no boundaries, so omission is detectable only
        # through the independently assigned native attempts.
        arm = next(arm for arm in bad if arm[1] == "A")
        assert _replay(store.archive, good[arm])["disposition"] == "NO_SAMPLED_RECORDS"
        with pytest.raises(ArchiveError, match="^capture_missing_terminal$"):
            _replay(store.archive, bad[arm])
        return bad

    trial = store.trial(capture_fixture=fixture)
    report = store.decisions.publish(QUESTION, **SCOPE, trial=trial)
    assert "capture_missing_terminal" in report["result"]["trial"]["custody_issues"]
    assert report["result"]["trial"]["resolution"] == "UNVERIFIED_SOURCES"
    assert report["numerator"] == 0 < report["denominator"]


def test_forged_disposition_withholds_verification(tmp_path, go_capture):
    store = Store(tmp_path)
    valid = native_cuts(go_capture)

    def fixture(store, name, rows):
        bindings = valid(store, name, rows)
        arm = next(arm for arm in bindings if arm[1] == "B")
        binding = bindings[arm]
        archive = store.archive
        assert _replay(archive, binding)["disposition"] == "COMPLETE"

        # A forged drain disagrees even though the archived cut is genuine.
        assigned = [{"block_id": arm[0], "attempts": [
            {"arm": arm[1], "attempt_id": attempt} for attempt in binding.attempts
        ]}]
        finishes = {row.attempt_id: row for row in rows["finishes"] if row.attempt_id in binding.attempts}
        window = next(row for row in rows["windows"] if (row.block_id, row.arm) == arm)
        drain = next(row for row in rows["drains"] if (row.block_id, row.arm) == arm)
        registration = SimpleNamespace(witness_id="outer", collector_id="capture", main_milestones=False)
        assert pairs._audit_capture(archive, {arm: binding}, assigned, registration, finishes,
                                    {arm: window}, {arm: drain}) == (set(), [])
        forged = replace(drain, disposition="OVERFLOW")
        assert pairs._audit_capture(archive, {arm: binding}, assigned, registration, finishes,
                                    {arm: window}, {arm: forged}) == (
            {"capture_drain_disposition_disagrees"}, [],
        )

        # Even a closed archive cut cannot add a disposition to the native wire format.
        source = "forged-disposition"
        path = store.root / f"{source}.jsonl"
        header, *records = store.policies[binding.capture_source].path.read_bytes().splitlines(keepends=True)
        row = {**json.loads(header), "disposition": forged.disposition}
        path.write_bytes(json.dumps(row).encode() + b"\n" + b"".join(records))
        fields = {**capture.SCHEMAS[capture.CUT_SCHEMA][0], "disposition": str}
        store.policies[source] = ExportPolicy(path, "capture", capture.CUT_SCHEMA, fields, ("row_key",))
        cut = store.archive.publish_cut(source, binding.generation)
        assert cut["manifest"]["status"] == "CLOSED"
        bindings[arm] = replace(binding, capture_cut=cut["cut_id"], capture_source=source)
        with pytest.raises(ArchiveError, match="^capture_row_shape$"):
            _replay(store.archive, bindings[arm])
        return bindings

    trial = store.trial(capture_fixture=fixture)
    report = store.decisions.publish(QUESTION, **SCOPE, trial=trial)
    assert report["result"]["trial"]["custody_issues"] == ["capture_row_shape"]
    assert report["result"]["trial"]["resolution"] == "UNVERIFIED_SOURCES"
    assert report["numerator"] == 0 < report["denominator"]


def test_completed_oracle_rejection_keeps_assignment(tmp_path, go_capture, monkeypatch):
    store = Store(tmp_path)
    emit_native = native_cuts(go_capture)

    # Preserve a real completion and its oracle identity while recording a
    # rejection for exactly one assigned attempt before the owner export.
    rejected = []

    def finish(*args):
        row = pairs.Finish(*args)
        if not rejected and ":B:" in row.attempt_id:
            rejected.append(row.attempt_id)
            return replace(row, oracle_verified=False)
        return row

    def fixture(store, name, rows):
        row = next(row for row in rows["finishes"] if row.attempt_id == rejected[0])
        assert row.disposition == "completed" and row.oracle_sha256 == ORACLE
        assert row.oracle_verified is False
        bindings = emit_native(store, name, rows)
        block, arm, _ = rejected[0].split(":")
        binding = bindings[block, arm]
        assert _replay(store.archive, binding)["disposition"] == "COMPLETE"
        terminals = capture.read_terminals(store.archive, binding, witness="outer")
        assert terminals[binding.attempts[rejected[0]]]["row"]["disposition"] == "COMPLETED"
        return bindings

    monkeypatch.setattr(report_fixtures, "pairs", SimpleNamespace(**{**vars(pairs), "Finish": finish}))
    trial = store.trial(capture_fixture=fixture)
    seals = [pairs.read(store.trials, digest) for digest in trial]
    summary = pairs.summarize(*seals, archive=store.archive).record()
    assert summary["custody_issues"] == []
    arm = summary["arms"]["B"]
    assert arm["scheduled"] == arm["started"] == arm["completed"] == 10
    assert arm["verified"] == arm["paired"] == 9
    assert arm["reasons"] == {"missing_or_failed_oracle": 1}
