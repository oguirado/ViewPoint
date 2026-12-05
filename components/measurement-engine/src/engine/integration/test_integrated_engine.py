"""Cross-unit replay of Go recorder exports and offline fault contrasts."""

from dataclasses import replace
from itertools import count
import json
import os
from pathlib import Path
import shutil
import subprocess

import pytest

from engine.custody.archive import ArchiveError, ExportPolicy
from engine.custody.capture import CaptureBinding, CUT_SCHEMA, TERMINAL_SCHEMA, export_policy
from engine.report.test_decision import BINDING, QUESTION, SCOPE, Store
from engine.safety.witness import AdmissionClosed, EvidenceRejected, RAM_FLOOR_BYTES, Witness
from engine.trials import pairs


def _resolve_go():
    found = shutil.which("go")
    if found:
        return found
    for candidate in ("/usr/local/go/bin/go", "/usr/lib/go/bin/go", "/opt/go/bin/go"):
        path = Path(candidate)
        if path.is_file() and os.access(path, os.X_OK):
            return candidate
    pytest.fail("Go toolchain not found on PATH or in known install directories")


@pytest.fixture(scope="session")
def go_capture(tmp_path_factory):
    binary = tmp_path_factory.mktemp("build") / "capture_fixture"
    fixture = Path(__file__).with_name("capture_fixture.go")
    recorder = fixture.parents[1] / "capture"
    go = _resolve_go()
    env = {**os.environ, "GOTOOLCHAIN": "local"}
    subprocess.run([go, "build", "-o", binary, fixture], cwd=recorder, check=True, env=env)
    return binary


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


def native_cuts(binary, fault=None, *, milestones=False):
    streams = count(1)

    def seal(store, name, rows):
        finishes = {}
        for row in rows["finishes"]:
            block, arm, _ = row.attempt_id.split(":")
            finishes.setdefault((block, arm), []).append(row)
        inputs, bindings = [], {}
        for drain in rows["drains"]:
            arm = (drain.block_id, drain.arm)
            attempts = {
                finish.attempt_id: index
                for index, finish in enumerate(finishes[arm], start=1)
            }
            producer = next(streams)
            source = f"{name}-{producer}"
            capture_source, terminal_source = f"{source}-cut", f"{source}-terminal"
            capture_path = store.root / f"{capture_source}.jsonl"
            terminal_path = store.root / f"{terminal_source}.jsonl"
            inputs.append({
                "Producer": producer, "Offers": drain.offered, "Cut": str(capture_path),
                "Terminal": str(terminal_path), "Milestones": milestones and drain.profile == "sampled",
                "Attempts": [{"ID": attempts[row.attempt_id], "Start": row.started.ns,
                              "Finish": row.finished.ns} for row in finishes[arm]],
            })
            bindings[arm] = {
                "capture_source": capture_source, "terminal_source": terminal_source,
                "generation": "export", "producer": producer, "clock_domain": 7,
                "first": int(bool(drain.offered)), "last": drain.offered, "attempts": attempts,
            }

        subprocess.run([binary], input=json.dumps(inputs), text=True, check=True)
        fault_index = None
        if fault:
            candidates = (i for i, row in enumerate(inputs)
                          if bool(row["Offers"]) == (fault == "milestone"))
            fault_index = next(candidates, None)
        for index, ((arm, binding), item) in enumerate(zip(bindings.items(), inputs, strict=True)):
            capture_path, terminal_path = Path(item["Cut"]), Path(item["Terminal"])
            target = index == fault_index
            store.policies[binding["capture_source"]] = export_policy(capture_path, "capture", CUT_SCHEMA)
            store.policies[binding["terminal_source"]] = export_policy(terminal_path, "outer", TERMINAL_SCHEMA)
            if target and fault == "missing":
                # Retain a closed journal with an unrelated terminal. The OFF arm
                # has no optional boundary from which to infer the missing attempt.
                terminal = json.loads(terminal_path.read_bytes())
                terminal_path.write_text(json.dumps({**terminal, "attempt": 2}) + "\n")
            elif target and fault == "schemaless":
                terminal = json.loads(terminal_path.read_bytes())
                del terminal["schema"]
                terminal["disposition"] = 1
                terminal_path.write_text(json.dumps(terminal) + "\n")
                with pytest.raises(ArchiveError, match="unapproved_row"):
                    store.archive.publish_cut(binding["terminal_source"], "export", mandatory=True)
                # A historical permissive registration cannot launder legacy rows.
                store.policies[binding["terminal_source"]] = ExportPolicy(
                    terminal_path, "outer", TERMINAL_SCHEMA,
                    dict.fromkeys(terminal, int), ("producer", "attempt"),
                )
            elif target and fault == "milestone":
                rows = [json.loads(line) for line in capture_path.read_bytes().splitlines()]
                rows[1]["boundary"]["attempt"] = 2
                capture_path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            elif target and fault == "clock":
                terminal = json.loads(terminal_path.read_bytes())
                terminal_path.write_text(json.dumps({**terminal, "clock_domain": 8}) + "\n")

            archive = store.archive
            cut = archive.publish_cut(binding["capture_source"], "export")
            terminal = archive.publish_cut(binding["terminal_source"], "export", mandatory=True)
            capture = CaptureBinding(**binding, capture_cut=cut["cut_id"], terminal_cut=terminal["cut_id"])
            if target and fault == "unbound":
                capture = replace(capture, generation="foreign")
            bindings[arm] = capture
        return bindings

    return seal


def test_go_to_archive_trials_report_and_crash_reindex(store, go_capture):
    trial = store.trial(capture_fixture=native_cuts(go_capture))
    seals = tuple(pairs.read(store.trials, digest) for digest in trial)
    unaudited = pairs.summarize(*seals).record(pairs.SUMMARY)
    assert unaudited["resolution"] == "UNVERIFIED_CUSTODY"
    assert "capture_archive_required" in unaudited["custody_issues"]
    summary = pairs.summarize(*seals, archive=store.archive).record(pairs.SUMMARY)
    assert summary["custody_issues"] == []
    report = store.decisions.publish(QUESTION, **SCOPE, trial=trial)
    assert report["numerator"] == report["denominator"] > 0
    saved = store.decisions.replay(report["value_id"], rows=True)
    native = pairs.capture_cut_ids(seals[2])
    assert native
    assert native <= {row["cut_id"] for row in saved["coordinates"]}
    schemas = {
        store.archive.row(row["digest"], row["line"])["row"]["schema"]
        for row in saved["coordinates"] if row["cut_id"] in native
    }
    assert schemas == {CUT_SCHEMA, TERMINAL_SCHEMA}

    store.archive.index.unlink()
    assert store.archive.reindex()["status"] == "COMPLETE"
    assert store.decisions.replay(report["value_id"], rows=True) == saved


@pytest.mark.parametrize(("fault", "reason"), [
    ("missing", "capture_missing_terminal"),
    ("schemaless", "capture_row_shape"),
    ("clock", "capture_terminal_clock_unbound"),
    ("unbound", "capture_source_unbound"),
])
def test_capture_fault_withholds_trial_and_report(store, go_capture, fault, reason):
    trial = store.trial(capture_fixture=native_cuts(go_capture, fault))
    report = store.decisions.publish(QUESTION, **SCOPE, trial=trial)
    assert reason in report["result"]["trial"]["custody_issues"]
    assert report["result"]["trial"]["resolution"] == "UNVERIFIED_SOURCES"
    assert report["result"]["disposition"] == "OPTIMISE"
    assert report["numerator"] == 0 < report["denominator"]


@pytest.mark.parametrize(("fault", "reason", "status"), [
    ("foreign", "unverified_selected_coordinate", "REPLAYED"),
    ("conflicting", "immutable_native_key_conflict", "REPLAYED"),
    ("omitted_stop", "omitted_owner_stop", "STOPPED"),
])
def test_fixture_custody_faults_reach_report(store, go_capture, fault, reason, status):
    trial = store.trial(capture_fixture=native_cuts(go_capture), **{fault: True})
    report = store.decisions.publish(QUESTION, **SCOPE, trial=trial)
    assert report["status"] == status
    assert reason in report["result"]["trial"]["custody_issues"]
    assert report["numerator"] == 0 < report["denominator"]
    if status == "STOPPED":
        (entry,) = report["terminal"]["witnesses"]
        row = store.archive.row(entry["coordinate"]["digest"], entry["coordinate"]["line"])
        assert row["row"]["body"]["disposition"] == "stopped"


@pytest.mark.parametrize(("cpu", "latency", "disposition"), [
    (30, 60_000, "INTEGRATE"),
    (42, 60_000, "OPTIMISE"),
    (30, 180_000, "DISCARD"),
])
def test_main_budget_and_live_product_harm_are_independent(store, go_capture, cpu, latency, disposition):
    live = {"origin": "live", "live_binding": BINDING, "capture_fixture": native_cuts(go_capture)}
    question = "Q-MAIN-1"
    product = store.trial(question=question, reference_profile="boundary", candidate_latency_ns=latency, **live)
    aa = store.trial(name="product-aa", question=question, reference_profile="boundary", mode="aa", **live)
    overhead = store.trial(name="overhead", baseline_id="candidate", collector_cpu_ns=cpu, **live)
    overhead_aa = store.trial(name="overhead-aa", baseline_id="candidate", mode="aa", **live)
    comparison = store.witness(
        "comparison", question, origin="live", owner_binding_sha256=BINDING, registration_sha256=product[0],
        endpoint="verified_frame_release", unit="ms", direction="lower", baseline=100, candidate=70,
        effect_low=-31, effect_high=-29, min_worthwhile=20, parity=True,
    )
    report = store.decisions.publish(
        question, **SCOPE, trial=product, aa_trial=aa, overhead_trial=overhead, overhead_aa_trial=overhead_aa,
        comparison_cut=comparison, witness_sources={"comparison": "independent"},
        verified_owner_binding_sha256=BINDING,
    )
    result = report["result"]
    assert result["disposition"] == disposition
    assert result["overhead_trial"]["physical_overhead"]["budget_resolution"] == "UNDER_TARGET"
    if cpu > 41:
        assert result["applicable_budget_resolution"] is None
        assert "main_scope_budget_exceeded" in report["missing"]
    else:
        assert result["applicable_budget_resolution"] == "UNDER_TARGET"
    if disposition == "DISCARD":
        assert result["trial"]["resolution"] == "EXCEEDS_TARGET"

    withdrawn = store.decisions.replay(report["value_id"])
    assert withdrawn["status"] == "AUSENTE"
    assert "live_owner_binding_unverified" in withdrawn["missing"]
    assert store.decisions.replay(report["value_id"], verified_owner_binding_sha256=BINDING) == report


@pytest.mark.parametrize(("fault", "disposition"), [(None, "INTEGRATE"), ("milestone", "OPTIMISE")])
def test_main_milestones_use_all_independently_timed_scopes(store, go_capture, fault, disposition):
    native = native_cuts(go_capture, fault, milestones=True)
    live = {"origin": "live", "live_binding": BINDING, "capture_fixture": native,
            "main_milestones": True, "scopes": 2}
    trial = store.trial(collector_cpu_ns=60, **live)
    aa = store.trial(name="control", mode="aa", **live)
    report = store.decisions.publish(
        QUESTION, **SCOPE, trial=trial, aa_trial=aa, verified_owner_binding_sha256=BINDING,
    )
    assert report["result"]["disposition"] == disposition
    if fault:
        assert "main_milestone_selection_unverified" in report["result"]["trial"]["custody_issues"]
    else:
        assert report["result"]["applicable_budget_resolution"] == "UNDER_TARGET"


def test_parada_and_early_release_override_clean_trial(store, go_capture):
    trial = store.trial(capture_fixture=native_cuts(go_capture))
    now = [20]
    with Witness(store.root / "supervisor.sqlite3", owner="owner", observer="observer",
                 clock_domain="fixture", clock_ns=lambda: now[0], max_capacity_age_ns=10) as witness:
        witness.grant_clearance("owner", custody_intact=True)
        witness.observe_capacity("owner", available_bytes=RAM_FLOOR_BYTES + 1000, observed_ns=now[0])
        witness.reserve("owner", "attempt", process_identity="process", generation=1, reserved_bytes=10)
        witness.stop("owner", reason="PARADA", trigger_ns=now[0])
        with pytest.raises(AdmissionClosed, match="PARADA"):
            witness.dispatch("owner", "attempt", lambda: pytest.fail("dispatch after stop"))
        with pytest.raises(EvidenceRejected, match="verified owned settlement"):
            witness.close_attempt("owner", "attempt")

        # Obtain a genuine owned close and plant a terminal before its drain.
        now[0] += 1
        witness.observe_drain("observer", "attempt", {
            "process_identity": "process", "generation": 1, "clock_domain": "fixture",
            "observed_ns": now[0], "process_retired": True, "leases_released": True,
            "resources_settled": True,
        })
        now[0] += 1
        witness.close_attempt("owner", "attempt")
        journal = witness.journal()

    drain = next(row for row in journal if row["kind"] == "drained")
    terminal = next(row for row in journal if row["kind"] == "terminal")
    cut = store.supervisor_cut(journal)
    settled = store.decisions.publish(QUESTION, **SCOPE, trial=trial, safety_cuts=[cut],
                                      safety_sources=["supervisor"])
    (clean,) = settled["terminal"]["witnesses"]
    assert clean["unsettled_attempts"] == []

    drain["seq"], terminal["seq"] = terminal["seq"], drain["seq"]
    # Use a new fixture export so the prior closed source remains immutable.
    fault_cut = store.supervisor_cut(journal, source="supervisor-fault")
    report = store.decisions.publish(
        QUESTION, **SCOPE, trial=trial, safety_cuts=[fault_cut], safety_sources=["supervisor-fault"],
    )
    assert report["status"] == "STOPPED"
    assert report["result"]["disposition"] == "OPTIMISE"
    (stop,) = report["terminal"]["witnesses"]
    assert stop["reason"] == "PARADA"
    assert stop["unsettled_attempts"] == ["attempt"]
    assert stop["settlement"]["attempt"]["terminal_seq"] is None
