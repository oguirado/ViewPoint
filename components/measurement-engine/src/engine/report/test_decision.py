"""Exercise reports against synthetic owner exports in real custody."""

from dataclasses import replace
from hashlib import sha256
import io
import json
import stat
import sys

import pytest

from engine.custody.archive import Archive, ExportPolicy
from engine.report import decision
from engine.report.budgets import capture_budget_issues
from engine.report.decision import DecisionReports, LEGACY_REDUCER, LIFECYCLE_SCHEMA, MISSING
from engine.report.decision import MAX_PUBLICATION_BYTES, TERMINAL_SCHEMA, VALUE_SCHEMA, WITNESS_SCHEMA, main, render
from engine.safety.witness import AdmissionClosed, RAM_FLOOR_BYTES, SCHEMA as SAFETY_SCHEMA, Witness
from engine.trials import pairs
from engine.trials.stat_certificate import canonical_bytes
from engine.upstream import adapters


QUESTION = "Q-TORO-3"
SCOPE = {"cell": "ordinary", "version": "v1", "owner": "decision-owner", "review_horizon": "next-wave"}
WORK, HOST, ORACLE, STOP, BINDING, OUTPUT = (digit * 64 for digit in "abcdef")
NULL = type(None)
TICK = {"clock": str, "ns": int}
TRIAL_FIELDS = {
    "kind": str, "native_key": str,
    "body": {
        "attempt_id": str, "witness_id": str, "block_id": str, "arm": str, "session_id": str,
        "producer_id": str, "profile": str, "disposition": str, "output_sha256": (str, NULL),
        "oracle_sha256": (str, NULL), "oracle_verified": bool, "offered": (TICK, int),
        "started": (TICK, NULL),
        **dict.fromkeys(("finished", "opened", "work_end", "workflow_end", "closed"), TICK),
        **dict.fromkeys(pairs.DIAGNOSTICS, (int, NULL)),
        **dict.fromkeys(set(pairs.DRAIN_COUNTS) - {"offered"}, int),
    },
}


class HistoricalReports(DecisionReports):
    def _reduce(self, question, params, inputs, parent, binding, *, reducer=None):
        if reducer is None:
            reducer = (decision.REDUCER if decision.REDUCER in decision.PREVIOUS_REDUCERS
                       else decision.V4_REDUCER)
        return super()._reduce(question, params, inputs, parent, binding, reducer=reducer)


class Store:
    def __init__(self, root, *, reports_class=HistoricalReports):
        self.root = root
        self.policies = {}
        self.trials = root / "trials"
        self.trials.mkdir()
        self.reports = root / "reports"
        self.reports_class = reports_class

    @property
    def archive(self):
        return Archive(self.root / "custody", self.policies, max_cut_bytes=100_000, disk_reserve_bytes=1)

    @property
    def decisions(self):
        return self.reports_class(self.archive, self.reports, self.trials)

    def cut(self, source, producer, schema, fields, keys, rows, *, exact_field=None):
        path = self.root / f"{source}.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        self.policies[source] = ExportPolicy(path, producer, schema, fields, keys, exact_field=exact_field)
        publication = self.archive.publish_cut(source, "export")
        assert publication["manifest"]["status"] == "CLOSED"
        return publication["cut_id"]

    def trial(
        self, *, name="tested", mode="decision", origin="fixture", missing_oracle=False,
        stopped=False, foreign=False, candidate_latency_ns=90_000, live_binding=None,
        omitted_stop=False, conflicting=False, question=QUESTION, reference_profile="off", baseline_id="baseline",
        collector_cpu_ns=30, offers=1, capture_fixture=None, scopes=1, main_milestones=False,
        candidate_profile=None, adjust_rows=None,
        qualified_stat=False, adjust_stat=None, aa_resolution_ns=None, min_worthwhile_ns=20_000,
        stat_authority_id="stat-authority", offer_offset_ns=0,
    ):
        profile = reference_profile if mode == "aa" else (
            candidate_profile or ("sampled" if main_milestones else "boundary")
        )
        design = pairs.Design(
            question=question, path="observation", cell=SCOPE["cell"], candidate_profile=profile,
            reference_profile=reference_profile, baseline_id=baseline_id,
            workload_sha256=WORK, environment_sha256=HOST, oracle_sha256=ORACLE, stop_policy_sha256=STOP,
            witness_id="outer", collector_id="capture", horizon_ns=900_000, arrival_tolerance_ns=0,
            min_worthwhile_ns=min_worthwhile_ns, max_tail_harm_ns=50_000, max_relative_ci_width_pct=2,
            seed=71, resamples=200, mode=mode, owner_binding_sha256=live_binding,
            native_capture=capture_fixture is not None, main_milestones=main_milestones,
            **({"stat_authority_id": stat_authority_id} if qualified_stat else {}),
            **({"aa_resolution_ns": aa_resolution_ns} if aa_resolution_ns is not None else {}),
        )
        blocks = [
            pairs.Block(f"{name}{i}", f"{name}-session-{i}", "ordinary", (offer_offset_ns,) * scopes)
            for i in range(10)
        ]
        registration = pairs.preregister(design, blocks)
        if qualified_stat:
            schedule = self.registered_schedule(pairs.assign(registration))
            design = replace(design, stat_schedule_sha256=sha256(canonical_bytes(schedule)).hexdigest())
            registration = pairs.preregister(design, blocks)
        assignments = pairs.assign(registration)
        rows = {kind: [] for kind in ("arrivals", "finishes", "windows", "drains")}
        placeholder = pairs.Source("1" * 64, "2" * 64, 1)
        for index, block in enumerate(assignments.record()["blocks"]):
            for position, arm in enumerate(block["order"]):
                opened = position * 10_000_000

                def tick(offset):
                    return pairs.Tick(block["session_id"], opened + offset)

                active = mode != "aa" and arm == "B"
                arm_profile = profile if arm == "B" else reference_profile
                captured = arm_profile != "off"
                reject = missing_oracle and active
                latency_ns = (candidate_latency_ns[index] if isinstance(candidate_latency_ns, tuple)
                              else candidate_latency_ns)
                count = offers if arm_profile in pairs.ACTIVE_PROFILES else 0
                for item in (item for item in block["attempts"] if item["arm"] == arm):
                    attempt, offset = item["attempt_id"], item["offset_ns"]
                    offered = tick(offset)
                    finished = tick(offset + (latency_ns if active else 100_000))
                    rows["arrivals"].append(pairs.Arrival(attempt, "outer", offered, placeholder))
                    rows["finishes"].append(pairs.Finish(
                        attempt, "outer", offered, finished,
                        "stopped" if stopped and active and position == 0 else "completed", placeholder,
                        OUTPUT, None if reject else ORACLE, not reject,
                    ))
                rows["windows"].append(pairs.Window(
                    block["block_id"], arm, block["session_id"], "outer", tick(0),
                    tick(1_000_000), tick(1_100_000), placeholder,
                    collector_cpu_ns=collector_cpu_ns if active else None,
                ))
                rows["drains"].append(pairs.Drain(
                    block["block_id"], arm, "capture" if captured else "outer", arm_profile,
                    tick(1_050_000), placeholder, count, 0, count, count, 0, count,
                    {"off": "ABSENT", "disabled": "NO_SAMPLED_RECORDS"}.get(arm_profile, "COMPLETE"),
                ))
        if omitted_stop:
            rows["finishes"][0] = replace(rows["finishes"][0], disposition="stopped")
        if adjust_rows is not None:
            adjust_rows(rows)
        for producer in ("outer", "capture"):
            selected = [(kind, i, row) for kind, group in rows.items() for i, row in enumerate(group)
                        if getattr(row, "producer_id", getattr(row, "witness_id", None)) == producer]
            if not selected:
                continue
            native = [pairs.native_row(row) for _, _, row in selected]
            if conflicting and producer == "outer":
                first = next(row for row in native if row["kind"] == "finishes")
                native.append({**first, "body": {**first["body"], "oracle_verified": False}})
            cut_id = self.cut(f"{name}-{producer}", producer, pairs.NATIVE_EVIDENCE, TRIAL_FIELDS,
                              ("native_key",), native)
            for (kind, i, row), entry in zip(selected, self.archive.read_cut(cut_id)["rows"][:len(selected)], strict=True):
                coord = entry["coordinate"]
                rows[kind][i] = replace(row, source=pairs.Source(cut_id, coord["digest"], coord["line"]))
        capture = None if capture_fixture is None else capture_fixture(self, name, rows)
        if foreign:
            row = rows["finishes"][0]
            rows["finishes"][0] = replace(row, source=replace(row.source, digest="9" * 64))
        if omitted_stop:
            del rows["finishes"][0]
        stat_cut = self.stat_cut(name, registration, assignments, rows, adjust_stat) if qualified_stat else None
        evidence = pairs.seal_evidence(assignments, **rows, origin=origin, capture=capture,
                                       **({"stat_cut": stat_cut} if stat_cut is not None else {}))
        seals = (registration, assignments, evidence)
        for seal in seals:
            pairs.publish(self.trials, seal)
        return tuple(seal.digest for seal in seals)

    def registered_schedule(self, assignments):
        schedule = []
        for block in assignments.record()["blocks"]:
            for attempt in sorted(block["attempts"], key=lambda row: (row["arm"], row["slot"])):
                arm = attempt["arm"]
                position = block["order"].index(arm)
                schedule.append({"occurrence_id": attempt["attempt_id"], "block_id": block["block_id"],
                                 "position": position, "arm": arm, "slot": attempt["slot"],
                                 "scheduled_ns": position * 10_000_000 + attempt["offset_ns"]})
        return schedule

    def stat_cut(self, name, registration, assignments, rows, adjust):
        clock = ["CLOCK_MONOTONIC", "fixture-boot", "fixture-time-namespace"]
        roster, captures = [], []
        for block in assignments.record()["blocks"]:
            bid, order = block["block_id"], block["order"]
            roster.append({"block_id": bid, "lease_id": f"lease-{bid}", "stratum": block["stratum"],
                           "order": order, "resets": [
                               {"arm": arm, "witness_id": f"reset-{bid}-{arm}", "clean": True,
                                "completed_ns": pos * 10_000_000}
                               for pos, arm in enumerate(order)
                           ]})
        for sequence, finish in enumerate(rows["finishes"]):
            source = finish.source
            captures.append({"occurrence_id": finish.attempt_id, "clock": clock,
                             "raw_coordinate": [source.cut_id, source.line, source.digest],
                             "physical_id": [clock[1], f"process-{name}", sequence]})
        proof = {"registration_sha256": registration.digest, "assignments_sha256": assignments.digest,
                 "blocks": roster, "schedule": self.registered_schedule(assignments),
                 "captures": captures, "clock": clock, "replication_unit": "reset_block",
                 "independent_leases": [row["lease_id"] for row in roster]}
        if adjust is not None:
            adjust(proof)
        fields = {"registration_sha256": str, "assignments_sha256": str,
                  "blocks": [{"block_id": str, "lease_id": str, "stratum": str, "order": str,
                              "resets": [{"arm": str, "witness_id": str, "clean": bool, "completed_ns": int}]}],
                  "schedule": [{"occurrence_id": str, "block_id": str, "position": int, "arm": str,
                                "slot": int, "scheduled_ns": int}],
                  "captures": [{"occurrence_id": str, "clock": [str], "raw_coordinate": [(str, int)],
                                "physical_id": [(str, int)]}],
                  "clock": [str], "replication_unit": str, "independent_leases": [str]}
        producer = registration.record()["design"]["stat_authority_id"]
        return self.cut(f"{name}-stat", producer, pairs.STAT_AUTHORITY, fields,
                        ("registration_sha256",), [proof])

    def economic_cuts(self, *, cost=None, accepted=True, consumption=True, detail=False, version="fixture",
                      attempt_times=(1, 2), attempt_costs=None, adjust_attempts=None, adjust_lifecycle=None):
        attempts = [{"wave_id": "wave", "slot_id": "slot", "attempt": i, "outcome": "done",
                     "t_end_ms": attempt_times[i - 1], "cost_micro_usd": (
                         cost if attempt_costs is None else attempt_costs[i - 1]
                     ), "cost_meaning": "metered_spend_usd",
                     "host_elapsed_ms": i * 100, "relaunch_of": "prior-slot" if i == 2 else None}
                    for i in (1, 2)]
        attempts.append(attempts[0].copy())
        if adjust_attempts:
            adjust_attempts(attempts)
        swarm = self.cut(
            "swarm", "swarm", "swarm.receipt.v1",
            {"wave_id": str, "slot_id": str, "attempt": int, "outcome": str, "t_end_ms": int,
             "cost_micro_usd": (int, NULL), "cost_rem_pico": int, "cost_meaning": str, "launched": bool,
             "host_elapsed_ms": int, "relaunch_of": (str, NULL)},
            ("wave_id", "slot_id", "attempt"), attempts,
        )
        fields = dict.fromkeys(("native_key", "kind", "campaign_id", "work_id", "revision_id",
                                "accepter", "acceptance_scope", "consumer_id", "consumption_witness",
                                "wave_id", "model", "role", "reason"), str)
        fields["effective_at_utc"] = int
        common = {"campaign_id": "campaign", "work_id": "logical-work"}
        lifecycle = [
            {**common, "native_key": f"accept:{revision}", "kind": "accepted", "revision_id": revision,
             "accepter": "decision-owner", "acceptance_scope": "revision", "effective_at_utc": 200}
            for revision in ("initial", "retry") if accepted
        ]
        if consumption:
            lifecycle.append({**common, "native_key": "use:retry", "kind": "used_downstream",
                              "revision_id": "retry", "consumer_id": "later-decision",
                              "consumption_witness": "receipt"})
        if detail:
            lifecycle.extend([
                {**common, "native_key": "wave", "kind": "accepted", "wave_id": "wave",
                 "accepter": "decision-owner", "acceptance_scope": "wave"},
                {**common, "native_key": "turn", "kind": "turn_observed", "model": "claude-opus", "role": "lead"},
                {**common, "native_key": "review", "kind": "reviewed", "reason": "replay-fidelity"},
                {**common, "native_key": "revision", "kind": "revision_requested", "reason": "rework"},
                {**common, "native_key": "accept:expired-window", "kind": "accepted", "revision_id": "older",
                 "work_id": "older-work", "accepter": "decision-owner", "acceptance_scope": "revision",
                 "effective_at_utc": 50},
                {**common, "native_key": "use:older", "kind": "used_downstream", "work_id": "older-work",
                 "revision_id": "older", "consumer_id": "later-decision", "consumption_witness": "older-use"},
            ])
        if adjust_lifecycle:
            adjust_lifecycle(lifecycle)
        if any("work_id" in row and row["work_id"] is None for row in lifecycle):
            fields["work_id"] = (str, NULL)
        lifecycle_cut = self.cut(
            "owner-journal", "decision-owner", LIFECYCLE_SCHEMA, fields, ("native_key",), lifecycle,
        )
        return {
            "campaign": "campaign", "upstream_cuts": [swarm], "lifecycle_cuts": [lifecycle_cut],
            "upstream_bindings": {"swarm": {"producer_version": version, "campaign_id": "campaign"}},
            "lifecycle_bindings": {"owner-journal": version},
            "authorized_accepters": [("campaign", "decision-owner")],
            "ingested_at_utc": 250,
        }

    def witness(self, kind, question, **fields):
        row = {"kind": kind, "question_id": question, "cell": SCOPE["cell"], "version": SCOPE["version"],
               "campaign": None, "origin": "fixture", **fields}
        grammar = {key: ({"numerator": int, "denominator": int} if type(value) is dict else type(value))
                   for key, value in row.items()}
        return self.cut(kind, "independent", WITNESS_SCHEMA, grammar,
                        ("kind", "question_id", "cell", "version"), [row])

    def supervisor_cut(self, rows, source="supervisor"):
        selected = {key: rule for key, rule in (
            ("seq", int), ("kind", str), ("attempt_id", (str, NULL)), ("reason", str),
            ("trigger_ns", int), ("observed_ns", int), ("admission_closed_ns", int), ("clock_domain", str),
            ("process_identity", str), ("generation", int), ("reserved_bytes", int), ("released_bytes", int),
            ("drain_ns", int), ("drain_clock_domain", str), ("process_retired", bool),
            ("leases_released", bool), ("resources_settled", bool),
        )}
        return self.cut(source, "owner", SAFETY_SCHEMA, selected, ("seq",),
                        [{key: value for key, value in row.items() if key in selected} for row in rows])


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)


@pytest.fixture
def v5_store(tmp_path):
    return Store(tmp_path, reports_class=DecisionReports)


@pytest.mark.parametrize("difference,question_bound,cpu,direction,matched,disposition,gain_reason,issue", [
    pytest.param(-6, {"numerator": -3, "denominator": 2}, 30, "lower", True, "INTEGRATE",
                 "benefit_clears_matched_aa_floor", None, id="small-gain"),
    pytest.param(-5, -2, 30, "lower", True, "OPTIMISE", "benefit_at_matched_aa_floor", None, id="trial-tie"),
    pytest.param(-4, -2, 30, "lower", True, "OPTIMISE", "benefit_not_resolved_above_matched_aa_floor",
                 None, id="trial-unresolved"),
    pytest.param(-6, -2, 42, "lower", True, "OPTIMISE", "benefit_clears_matched_aa_floor",
                 None, id="protected-budget"),
    pytest.param(-6, -1, 30, "lower", True, "OPTIMISE", "benefit_clears_matched_aa_floor",
                 "benefit_at_matched_aa_floor", id="comparison-tie"),
    pytest.param(-6, 0, 30, "lower", True, "OPTIMISE", "benefit_clears_matched_aa_floor",
                 "benefit_not_resolved_above_matched_aa_floor", id="comparison-unresolved"),
    pytest.param(-6, 2, 30, "higher", True, "INTEGRATE", "benefit_clears_matched_aa_floor",
                 None, id="comparison-higher-gain"),
    pytest.param(-6, -2, 30, "higher", True, "OPTIMISE", "benefit_clears_matched_aa_floor",
                 "benefit_not_resolved_above_matched_aa_floor", id="comparison-higher-harm"),
    pytest.param(-6, -2, 30, "lower", False, "OPTIMISE", "benefit_clears_matched_aa_floor",
                 "comparison_witness_unverified", id="wrong-aa-registration"),
    pytest.param(5, -2, 30, "lower", True, "OPTIMISE", "benefit_not_resolved_above_matched_aa_floor",
                 None, id="harm-at-resolution"),
    pytest.param(6, -2, 30, "lower", True, "DISCARD", "protected_stratum_tail_unresolved",
                 None, id="harm-beyond-resolution"),
    pytest.param((2000, 3100) * 5, -2, 30, "lower", True, "DISCARD", "protected_outcome_or_support_unresolved",
                 "target_unresolved", id="harm-straddles-budget"),
    pytest.param((500, 2600) * 5, -2, 30, "lower", True, "DISCARD", "protected_outcome_or_support_unresolved",
                 "insufficient_precision", id="harm-imprecise-budget"),
])
def test_v5_normal_report_uses_matched_floor_and_keeps_protected_budget(
    v5_store, difference, question_bound, cpu, direction, matched, disposition, gain_reason, issue,
    monkeypatch, capsys,
):
    store = v5_store
    question = "Q-MAIN-1"
    live = {"origin": "live", "live_binding": BINDING, "qualified_stat": True, "min_worthwhile_ns": 0}
    latencies = (tuple(100_000 + effect for effect in difference)
                 if isinstance(difference, tuple) else 100_000 + difference)
    product = store.trial(question=question, reference_profile="boundary", candidate_latency_ns=latencies, **live)
    control = store.trial(name="control", question=question, reference_profile="boundary",
                          mode="aa", aa_resolution_ns=5, **live)
    overhead = store.trial(name="overhead", baseline_id="candidate", collector_cpu_ns=cpu, **live)
    overhead_aa = store.trial(name="overhead-aa", baseline_id="candidate", mode="aa",
                              aa_resolution_ns=5, **live)
    candidate = pairs._wire_exact(100 + pairs.exact_ns(question_bound))
    comparison = store.witness(
        "comparison", question, origin="live", owner_binding_sha256=BINDING, registration_sha256=product[0],
        matched_aa_registration_sha256=control[0] if matched else product[0],
        endpoint="verified_frame_release", unit="ns", direction=direction, baseline=100,
        candidate=candidate, effect_low=question_bound, effect_high=question_bound,
        matched_aa_floor=1, parity=True,
    )
    parameters = dict(question_id=question, **SCOPE, trial=product, aa_trial=control,
                      overhead_trial=overhead, overhead_aa_trial=overhead_aa, comparison_cut=comparison,
                      witness_sources={"comparison": "independent"})
    common = ["--archive", str(store.archive.root), "--reports", str(store.reports),
              "--trials", str(store.trials), "--max-cut-bytes", "100000", "--disk-reserve-bytes", "1",
              "--verified-owner-binding", BINDING]
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(parameters)))
    assert main(common + ["publish"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["reducer"] == "viewpoint.decision.v5"
    assert report["result"]["disposition"] == disposition
    assert report["result"]["trial"]["gain_reason"] == gain_reason
    trial = report["result"]["trial"]
    if isinstance(difference, tuple):
        assert trial["intervals"]["tail_delta_ns"]["interval"] == [min(difference), max(difference)]
        assert trial["resolution"] == issue.upper()
    else:
        assert trial["point"]["tail_delta_ns"] == difference
    if isinstance(question_bound, dict):
        assert "Δ -1.5 [MEASURED]" in render(report)
    if matched:
        assert report["result"]["comparison"]["effect"] == question_bound
    else:
        assert report["result"]["comparison"] is None
    if issue:
        assert issue in report["missing"]
    if disposition == "INTEGRATE":
        assert report["missing"] == []
    assert report["result"]["trial"]["noise_floor"]["resolution_ns"] == 5
    assert main(common + ["replay", report["value_id"], "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == report


def _duplicate_physical(proof):
    proof["captures"][1]["physical_id"] = proof["captures"][0]["physical_id"]


def _omit_deadline(proof):
    proof["schedule"].pop()


def _dirty_reset(proof):
    proof["blocks"][0]["resets"][1]["clean"] = False


@pytest.mark.parametrize("fault,reason", [
    (_duplicate_physical, "duplicate_physical_capture"),
    (_omit_deadline, "stat_external_schedule_or_capture_mismatch"),
    (_dirty_reset, "unproved_lease_reset"),
])
def test_v5_publication_withholds_invalid_independent_stat(v5_store, fault, reason):
    live = {"origin": "live", "live_binding": BINDING, "qualified_stat": True}
    trial = v5_store.trial(adjust_stat=fault, **live)
    control = v5_store.trial(name="control", mode="aa", aa_resolution_ns=5, **live)
    report = v5_store.decisions.publish(QUESTION, **SCOPE, trial=trial, aa_trial=control,
                                       verified_owner_binding_sha256=BINDING)
    assert report["result"]["trial"]["custody_issues"] == sorted([reason, "matched_aa_stat_authority_missing"])
    assert report["result"]["disposition"] == "OPTIMISE"
    assert_v5_report_reopens(v5_store, report)


def assert_v5_report_reopens(store, report):
    assert store.decisions.replay(report["value_id"], verified_owner_binding_sha256=BINDING) == report
    assert store.decisions.verify(verified_owner_binding_sha256=BINDING)["status"] == "COMPLETE"


@pytest.mark.parametrize("reset,valid", [
    (100_100, False), (1_025_000, False), (1_075_000, False),
    (1_100_000, True), (10_000_000, True), (10_000_001, False),
])
def test_v5_stat_reset_must_fit_between_full_workflows(v5_store, reset, valid):
    def adjust(proof):
        for block in proof["blocks"]:
            block["resets"][1]["completed_ns"] = reset

    trial = v5_store.trial(origin="live", live_binding=BINDING, qualified_stat=True, candidate_latency_ns=100_000,
                           offer_offset_ns=100, adjust_stat=adjust)
    report = v5_store.decisions.publish(QUESTION, **SCOPE, trial=trial, verified_owner_binding_sha256=BINDING)
    checked = report["result"]["trial"]
    assert checked["custody_issues"] == ([] if valid else ["unproved_lease_reset"])
    assert checked["live_workflow_verified"] is valid
    assert_v5_report_reopens(v5_store, report)


def test_v5_rational_paired_latency_reopens_and_renders(v5_store):
    trial = v5_store.trial(candidate_latency_ns=(99_993, 99_994) * 5)
    report = v5_store.decisions.publish(QUESTION, **SCOPE, trial=trial)
    result = report["result"]["trial"]
    assert result["point"]["tail_delta_ns"] == {"numerator": -13, "denominator": 2}
    assert result["paired_effect"] == -0.0000065
    assert "paired median ns -6.5 [TARGET]" in render(report)
    assert v5_store.decisions.replay(report["value_id"]) == report


def test_v5_live_comparison_requires_aa_registration(v5_store):
    trial = v5_store.trial(origin="live", live_binding=BINDING, qualified_stat=True)
    comparison = v5_store.witness(
        "comparison", QUESTION, origin="live", owner_binding_sha256=BINDING, registration_sha256=trial[0],
        endpoint="verified_frame_release", unit="ns", direction="lower", baseline=100,
        candidate=98, effect_low=-2, effect_high=-2, matched_aa_floor=1, parity=True,
    )
    report = v5_store.decisions.publish(
        QUESTION, **SCOPE, trial=trial, aa_trial=(), comparison_cut=comparison,
        witness_sources={"comparison": "independent"}, verified_owner_binding_sha256=BINDING,
    )
    assert report["result"]["trial"]["live_workflow_verified"]
    assert report["result"]["comparison"] is None
    assert "comparison_witness_unverified" in report["missing"]
    assert_v5_report_reopens(v5_store, report)


def test_v5_live_zero_width_aa_needs_registered_clock_resolution(v5_store):
    live = {"origin": "live", "live_binding": BINDING, "qualified_stat": True}
    trial = v5_store.trial(**live)
    control = v5_store.trial(name="control", mode="aa", **live)
    report = v5_store.decisions.publish(QUESTION, **SCOPE, trial=trial, aa_trial=control,
                                       verified_owner_binding_sha256=BINDING)
    assert report["result"]["trial"]["noise_floor"] is None
    assert report["result"]["disposition"] == "OPTIMISE"


@pytest.mark.parametrize("accepted,retry_at,retry_in_inventory,retry_cost,expected_cost,expected_ratio,reason", [
    (True, 102, True, 7, 14, 14, None),
    (False, 102, True, 7, 14, None, "zero_independently_accepted_work_in_window"),
    (True, 250, True, 7, None, None, "billed_attempt_window_mismatch"),
    (True, 250, False, None, 7, 7, None),
    (True, 102, True, None, None, None, "complete_comparable_window_cost_missing"),
])
def test_v5_economics_reduces_the_sealed_window(v5_store, accepted, retry_at, retry_in_inventory, retry_cost,
                                               expected_cost, expected_ratio, reason):
    question = "Q-TOOLS-7"
    evidence = v5_store.economic_cuts(accepted=accepted, detail=True,
                                      attempt_times=(101, retry_at), attempt_costs=(7, retry_cost))
    sources = {key: adapters.SourceBinding(**binding) for key, binding in evidence["upstream_bindings"].items()}
    reads = adapters.read_upstream(v5_store.archive, evidence["upstream_cuts"],
                                   bindings=sources, ingested_at_utc=evidence["ingested_at_utc"])
    billed = sorted(event.event_id for event in reads.events if event.event_id in reads.attempt_event_ids
                    and (retry_in_inventory or event.as_dict()["attempt"] == 1))
    billed = sorted(set(billed))
    scope = {"kind": "economics_inventory", "question_id": question, "cell": SCOPE["cell"],
             "version": SCOPE["version"], "campaign": "campaign", "origin": "fixture",
             "started_at_utc": 100, "ended_at_utc": 250}
    packs = [{"digest": "a" * 64, "claims": ["a", "b", "c", "d"], "verdict": None,
              "decisions": [{"claim_id": key, "disposition": value}
                            for key, value in zip("abc", ("KEEP", "FIX", "DROP"), strict=True)]}]
    inventory = {**scope, "billed_event_ids": billed, "packs": packs, "offered_work_ids": ["logical-work"]}
    grammar = {**{key: type(value) for key, value in scope.items()}, "billed_event_ids": [str],
               "offered_work_ids": [str],
               "packs": [{"digest": str, "claims": [str], "decisions": [{"claim_id": str, "disposition": str}],
                          "verdict": (str, NULL)}]}
    cut = v5_store.cut("inventory", "independent", WITNESS_SCHEMA, grammar, ("kind",), [inventory])
    window = v5_store.witness("elapsed_window", question, campaign="campaign",
                              started_at_utc=100, ended_at_utc=250)
    report = v5_store.decisions.publish(
        question, **SCOPE, **evidence, elapsed_window_cut=window, economics_inventory_cut=cut,
        witness_sources={"inventory": "independent", "elapsed_window": "independent"},
    )
    econ = report["result"]["economics"]
    assert econ["coverage"]["attempts"] == 2  # The first bill was transported twice.
    assert econ["coverage"]["observed_billed_attempts_outside_window"] == int(retry_at == 250)
    assert econ["accepted_work"] == (2 if accepted else 1)
    assert econ["accepted_work_in_window"] == int(accepted)
    assert econ["total_comparable_cost_micro_usd"] == expected_cost
    assert econ["cost_per_accepted_micro_usd"] == expected_ratio
    assert econ["pack_claim_review"][0]["shares"] == {
        key: {"numerator": 1, "denominator": 4} for key in ("KEEP", "FIX", "DROP", "unresolved")
    }
    assert "carbon_pack_verdict_missing" in report["missing"]
    if reason:
        assert reason in report["missing"]
    if expected_cost is not None:
        assert "complete_comparable_cost_missing" not in report["missing"]
    assert v5_store.decisions.replay(report["value_id"]) == report


def test_registered_report_replays_and_resolves_exact_source_after_reindex(store, capsys):
    trials = store.trial()
    reports = store.decisions
    assert reports.select("Q-MAIN-9")["id"] == QUESTION
    result = reports.publish("Q-MAIN-9", **SCOPE, trial=trials)
    stats = result["result"]["trial"]
    assert stats["baseline"] == pytest.approx(0.1)
    assert stats["candidate"] == pytest.approx(0.09)
    assert stats["paired_effect"] == pytest.approx(-0.01)
    assert stats["interval"] == pytest.approx([-0.01, -0.01])
    assert stats["coverage"]["A"]["scheduled"] == stats["coverage"]["B"]["verified"] == 10
    assert stats["physical_overhead"]["status"] == MISSING
    assert result["result"]["disposition"] == "OPTIMISE"
    value_id = result["value_id"]
    assert reports.publish(QUESTION, **SCOPE, trial=trials)["value_id"] == value_id
    assert result["numerator"] == result["denominator"] == 10

    store.archive.index.unlink()
    store.archive.reindex()
    with_rows = reports.replay(value_id, rows=True)
    assert {item["cut_id"] for item in with_rows["coordinates"]} == {
        item["cut_id"] for item in with_rows["input_digests"]
    }
    coord = next(item for item in with_rows["coordinates"] if item["source"] == "tested-capture")
    assert store.archive.row(coord["digest"], coord["line"])["row"]["kind"] == "drains"

    common = ["--archive", str(store.archive.root), "--reports", str(store.reports),
              "--trials", str(store.trials), "--max-cut-bytes", "100000", "--disk-reserve-bytes", "1"]
    assert main(common + ["value", value_id]) == 0
    printed = capsys.readouterr().out
    assert QUESTION in printed and value_id in printed and "OPTIMISE" in printed
    assert main(common + ["row", "--digest", coord["digest"], "--line", str(coord["line"])]) == 0
    assert json.loads(capsys.readouterr().out)["row"]["kind"] == "drains"


def test_registered_question_without_evidence_remains_open(store):
    report = store.decisions.publish("Q-MAIN-1", **SCOPE)
    assert report["custody_value_id"] is None
    assert report["result"]["trial"] is None
    assert report["result"]["disposition"] == "OPTIMISE"
    assert "paired_trial_missing" in report["missing"]
    assert "Sentinel entry to validated frame and reference release" in render(report)
    with pytest.raises(KeyError):
        store.decisions.publish("Q-UNKNOWN", **SCOPE)


def test_retry_counts_work_once_and_null_prices_stay_unknown(store):
    report = store.decisions.publish("Q-TOOLS-7", **SCOPE, **store.economic_cuts())
    economy = report["result"]["economics"]
    assert economy["accepted_work"] == economy["used_work"] == 1
    assert economy["coverage"]["attempts"] == economy["coverage"]["missing_price_attempts"] == 2
    assert economy["coverage"]["priced_attempts"] == 0
    assert economy["total_comparable_cost_micro_usd"] is None
    assert economy["cost_per_accepted_micro_usd"] is None
    assert economy["cost_per_used_micro_usd"] is None
    assert report["result"]["disposition"] == "OPTIMISE"
    printed = render(report)
    assert "priced 0 [TARGET]/2 [TARGET]" in printed
    assert f"µUSD/accepted undefined ({MISSING})" in printed


def test_zero_accepted_denominator_remains_undefined_with_known_cost(store):
    report = store.decisions.publish("Q-TOOLS-7", **SCOPE, **store.economic_cuts(cost=7, accepted=False))
    economy = report["result"]["economics"]
    assert economy["total_comparable_cost_micro_usd"] == 14
    assert economy["accepted_work"] == economy["used_work"] == 0
    assert economy["cost_per_accepted_micro_usd"] is None
    assert economy["cost_per_used_micro_usd"] is None


def test_acceptance_without_consumption_remains_unused(store):
    report = store.decisions.publish("Q-TOOLS-7", **SCOPE, **store.economic_cuts(cost=7, consumption=False))
    economy = report["result"]["economics"]
    assert economy["accepted_work"] == 1 and economy["used_work"] == 0
    assert economy["cost_per_accepted_micro_usd"] == 14
    assert economy["cost_per_used_micro_usd"] is None
    assert "downstream_consumption_coverage_missing" in report["missing"]


def test_missing_oracle_preserves_assignments_and_withholds_qualification(store):
    trial = store.trial(missing_oracle=True, origin="live", live_binding=BINDING)
    comparison = store.trial(name="control", mode="aa", origin="live", live_binding=BINDING)
    report = store.decisions.publish(
        QUESTION, **SCOPE, trial=trial, aa_trial=comparison, verified_owner_binding_sha256=BINDING,
    )
    arms = report["coverage"]["arms"]
    assert arms["B"]["scheduled"] == arms["B"]["completed"] == 10
    assert arms["B"]["verified"] == arms["A"]["paired"] == 0
    assert report["result"]["trial"]["paired_effect"] is None
    assert report["result"]["disposition"] == "OPTIMISE"
    assert "required_independent_oracle_missing_or_failed" in report["missing"]
    assert "missing_or_failed_oracle 10 [MEASURED]" in render(report)


def test_foreign_source_and_wrong_cell_cannot_qualify(store):
    trial = store.trial(foreign=True)
    report = store.decisions.publish(QUESTION, **SCOPE, trial=trial)
    assert "trial_source_coordinate_unverified" in report["missing"]
    assert report["result"]["trial"]["baseline"] is None
    assert report["numerator"] == 0 and report["denominator"] == 10
    for counts in report["coverage"]["arms"].values():
        assert counts["scheduled"] == counts["completed"] == 10
        assert counts["verified"] == counts["paired"] == 0
        assert counts["verified_share"] == counts["paired_share"] == 0.0
        assert counts["reasons"]["unverified_source_coordinate"] == 10
    with pytest.raises(ValueError, match="trial scope"):
        store.decisions.publish(QUESTION, **{**SCOPE, "cell": "other"}, trial=trial)


def test_expired_custody_parent_withdraws_result_and_preserves_coordinates(store):
    reports = store.decisions
    original = reports.publish(QUESTION, **SCOPE, trial=store.trial())
    value = reports.replay(original["value_id"], rows=True)
    store.archive.record_expiry(value["coordinates"][0]["digest"])
    store.archive.reindex()
    replayed = reports.replay(value["value_id"], rows=True)
    assert replayed["status"] == "AUSENTE"
    assert replayed["result"] is None
    assert replayed["coordinates"] == value["coordinates"]
    assert replayed["numerator"] == 0 and replayed["denominator"] == 10
    assert "custody_parent_unavailable" in replayed["missing"]


@pytest.mark.parametrize("candidate_latency_ns,disposition", [(90_000, "INTEGRATE"), (110_000, "DISCARD")])
def test_live_budget_disposition_requires_current_binding_and_aa(store, candidate_latency_ns, disposition):
    trial = store.trial(origin="live", live_binding=BINDING, candidate_latency_ns=candidate_latency_ns)
    control = store.trial(name="control", mode="aa", origin="live", live_binding=BINDING)
    reports = store.decisions
    unresolved = reports.publish(QUESTION, **SCOPE, trial=trial, verified_owner_binding_sha256=BINDING)
    assert unresolved["result"]["disposition"] == "OPTIMISE"
    report = reports.publish(
        QUESTION, **SCOPE, trial=trial, aa_trial=control, verified_owner_binding_sha256=BINDING,
    )
    assert report["result"]["disposition"] == disposition
    assert reports.replay(report["value_id"])["result"] is None
    assert reports.replay(report["value_id"], verified_owner_binding_sha256=BINDING) == report


def test_owner_hard_stop_publishes_terminal_before_the_report(store, monkeypatch):
    with Witness(store.root / "supervisor.sqlite3", owner="owner", observer="observer",
                 clock_domain="test", clock_ns=lambda: 20, max_capacity_age_ns=5) as witness:
        witness.stop("owner", reason="PARADA", trigger_ns=15)
        (stop,) = [row for row in witness.journal() if row["kind"] == "stop"]
    cut_id = store.supervisor_cut([stop])
    reports = store.decisions
    actual_publish = pairs.publish

    def check_order(directory, seal):
        if directory.name == "values":
            terminal_id = seal.record()["terminal_id"]
            terminal = pairs.read(reports.directory / "terminals", terminal_id).record(TERMINAL_SCHEMA)
            assert terminal["witnesses"][0]["reason"] == "PARADA"
        return actual_publish(directory, seal)

    monkeypatch.setattr(pairs, "publish", check_order)
    result = reports.publish("Q-MAIN-10", **SCOPE, safety_cuts=[cut_id], safety_sources=["supervisor"])
    assert result["status"] == "STOPPED"
    assert result["result"]["disposition"] == "OPTIMISE"
    assert result["terminal"]["disposition"] == "SAFETY_STOP"
    assert result["terminal"]["witnesses"][0]["coordinate"]["cut_id"] == cut_id
    assert result["terminal"]["witnesses"][0]["trigger_to_close_ns"] == 5
    assert "SAFETY_STOP" in render(result)


def test_independent_trial_stop_keeps_assigned_denominator_and_seals_terminal(store):
    result = store.decisions.publish(QUESTION, **SCOPE, trial=store.trial(stopped=True))
    assert result["status"] == "STOPPED"
    assert result["coverage"]["arms"]["B"]["scheduled"] == 10
    assert result["coverage"]["arms"]["B"]["dispositions"]["stopped"] > 0
    assert result["terminal"]["witnesses"][0]["kind"] == "independent_trial_stop"


@pytest.mark.parametrize("reason", ["DISPATCH_UNCERTAIN", "WITNESS_RECOVERY"])
def test_internal_stop_replays_settlement_and_missing_terminal_coverage(store, reason):
    tick = [20]
    spool = store.root / "supervisor.sqlite3"

    def supervisor():
        return Witness(spool, owner="owner", observer="observer", clock_domain="test",
                       clock_ns=lambda: tick[0], max_capacity_age_ns=10)

    def uncertain_start():
        raise RuntimeError("start outcome unknown")

    owned = {"process_identity": "owned-process", "generation": 1}
    with supervisor() as witness:
        witness.grant_clearance("owner", custody_intact=True)
        witness.observe_capacity("owner", available_bytes=RAM_FLOOR_BYTES + 1_000, observed_ns=tick[0])
        for attempt in ("settled", "held"):
            witness.reserve("owner", attempt, **owned, reserved_bytes=10)
        if reason == "DISPATCH_UNCERTAIN":
            with pytest.raises(RuntimeError, match="unknown"):
                witness.dispatch("owner", "held", uncertain_start)

    with supervisor() as witness:
        assert witness.admission_reason == reason
        with pytest.raises(AdmissionClosed):
            witness.reserve("owner", "refused", **owned, reserved_bytes=10)
        tick[0] += 3
        witness.observe_drain("observer", "settled", {
            **owned, "clock_domain": "test", "observed_ns": tick[0],
            "process_retired": True, "leases_released": True, "resources_settled": True,
        })
        tick[0] += 2
        witness.close_attempt("owner", "settled")
        rows = witness.journal()
    # Inject a start after stop into the sealed export to exercise forensic reporting.
    rows.append({"seq": rows[-1]["seq"] + 1, "kind": "attempt_started",
                 "attempt_id": "held", "clock_domain": "test", "observed_ns": tick[0]})
    cut = store.supervisor_cut(rows)
    report = store.decisions.publish("Q-MAIN-10", **SCOPE, safety_cuts=[cut], safety_sources=["supervisor"])
    (terminal,) = report["terminal"]["witnesses"]
    assert terminal["reason"] == reason
    assert terminal["starts_after_stop"] == 1
    assert terminal["refusals"] == {reason: 1}
    assert terminal["stop_to_drain_ns"] is None
    assert terminal["stop_to_settlement_ns"] is None
    assert terminal["unsettled_attempts"] == ["held"]
    assert terminal["terminal_coverage"] == {"reserved": 2, "verified_terminal": 1, "missing_attempts": ["held"]}
    assert terminal["settlement"]["settled"]["drain_seq"] < terminal["settlement"]["settled"]["terminal_seq"]
    assert terminal["settlement"]["held"] == {"drain_seq": None, "terminal_seq": None}


def test_omitted_stop_and_conflicting_native_coordinate_cannot_qualify(store):
    trial = store.trial(omitted_stop=True, conflicting=True, origin="live", live_binding=BINDING)
    result = store.decisions.publish(QUESTION, **SCOPE, trial=trial, verified_owner_binding_sha256=BINDING)
    assert result["status"] == "STOPPED"
    assert result["numerator"] == 0 and result["denominator"] == 10
    assert "immutable_native_key_conflict" in result["result"]["trial"]["custody_issues"]
    assert "omitted_relevant_native_row" in result["result"]["trial"]["custody_issues"]
    coordinate = result["terminal"]["witnesses"][0]["coordinate"]
    assert store.archive.row(coordinate["digest"], coordinate["line"])["row"]["body"]["disposition"] == "stopped"


def test_live_budget_breach_remains_applicable_when_economic_evidence_is_missing(store):
    trial = store.trial(origin="live", live_binding=BINDING, candidate_latency_ns=250_000)
    control = store.trial(name="control", mode="aa", origin="live", live_binding=BINDING)
    result = store.decisions.publish(
        QUESTION, **SCOPE, **store.economic_cuts(), trial=trial, aa_trial=control,
        verified_owner_binding_sha256=BINDING,
    )
    assert "complete_comparable_cost_missing" in result["missing"]
    assert result["result"]["disposition"] == "DISCARD"


@pytest.mark.parametrize("changes, reason", [
    ({"collector_cpu_ns": None}, "main_scope_cost_missing"),
    ({"collector_cpu_ns": 42}, "main_scope_budget_exceeded"),
    ({"offers": 2}, "main_scope_denominator_unverified"),
])
def test_owner_budget_blocks_observation_capture_report(store, changes, reason):
    live = {"origin": "live", "live_binding": BINDING}
    trial = store.trial(**changes, **live)
    control = store.trial(name="control", mode="aa", **live)
    report = store.decisions.publish("Q-MAIN-9", **SCOPE, trial=trial, aa_trial=control,
                                     verified_owner_binding_sha256=BINDING)
    assert report["question"]["id"] == QUESTION
    assert report["result"]["trial"]["physical_overhead"]["budget_resolution"] == "UNDER_TARGET"
    assert report["result"]["applicable_budget_resolution"] is None
    assert reason in report["missing"]
    assert report["result"]["disposition"] == "OPTIMISE"


@pytest.mark.parametrize("candidate_latency, overhead_latency, overhead_cpu, disposition", [
    (60_000, 90_000, 30, "INTEGRATE"),
    (60_000, 90_000, 42, "OPTIMISE"),
    (60_000, 110_000, 30, "OPTIMISE"),
    (90_000, 90_000, 30, "DISCARD"),
    ((70_000,) * 9 + (90_000,), 90_000, 30, "OPTIMISE"),
    (180_000, 90_000, 30, "DISCARD"),
])
def test_question_witness_and_independent_budget_gate_product_gain(store, candidate_latency,
                                                                  overhead_latency, overhead_cpu, disposition):
    question = "Q-MAIN-1"
    live = {"origin": "live", "live_binding": BINDING}
    product = store.trial(question=question, reference_profile="boundary",
                          candidate_latency_ns=candidate_latency, **live)
    product_aa = store.trial(name="product-aa", question=question, reference_profile="boundary", mode="aa", **live)
    overhead = store.trial(name="overhead", baseline_id="candidate", candidate_latency_ns=overhead_latency,
                           collector_cpu_ns=overhead_cpu, **live)
    overhead_aa = store.trial(name="overhead-aa", baseline_id="candidate", mode="aa", **live)
    comparison = store.witness(
        "comparison", question, origin="live", owner_binding_sha256=BINDING, registration_sha256=product[0],
        endpoint="verified_frame_release", unit="ms", direction="lower", baseline=100, candidate=70,
        effect_low=-31, effect_high=-29, min_worthwhile=20, parity=True,
    )
    evidence = {
        "trial": product, "aa_trial": product_aa, "overhead_trial": overhead, "overhead_aa_trial": overhead_aa,
        "comparison_cut": comparison, "verified_owner_binding_sha256": BINDING,
    }
    invalid = store.decisions.publish(question, **SCOPE, **evidence)
    assert "comparison_witness_unverified" in invalid["missing"]
    if disposition != "DISCARD":
        assert invalid["result"]["disposition"] == "OPTIMISE"
    report = store.decisions.publish(question, **SCOPE, **evidence, witness_sources={"comparison": "independent"})
    trial = report["result"]["trial"]
    assert trial["reference_profile"] == trial["candidate_profile"] == "boundary"
    assert trial["baseline_id"] != trial["candidate_id"]
    median_latency = candidate_latency[0] if isinstance(candidate_latency, tuple) else candidate_latency
    assert trial["point"]["paired_median_ns"] == median_latency - 100_000
    assert trial["intervals"]["paired_median_ns"]["interval"]
    assert trial["order_sensitivity"]["AB"]["tail_delta_ns"] is not None
    assert trial["witness_grade"] == "verified"
    assert report["result"]["comparison"]["coordinate"]["cut_id"] == comparison
    assert report["result"]["disposition"] == disposition
    if candidate_latency == 180_000:
        assert trial["resolution"] == "EXCEEDS_TARGET"
        assert report["result"]["applicable_budget_resolution"] == "UNDER_TARGET"
        unmatched = store.decisions.publish(question, **SCOPE, **dict(evidence, aa_trial=()))
        assert unmatched["result"]["disposition"] == "OPTIMISE"
        with Witness(store.root / "supervisor.sqlite3", owner="owner", observer="observer",
                     clock_domain="test", clock_ns=lambda: 20, max_capacity_age_ns=5) as witness:
            witness.stop("owner", reason="PARADA", trigger_ns=15)
            stop_cut = store.supervisor_cut([row for row in witness.journal() if row["kind"] == "stop"])
        stopped = store.decisions.publish(question, **SCOPE, **evidence,
                                          safety_cuts=[stop_cut], safety_sources=["supervisor"])
        assert stopped["status"] == "STOPPED"
        assert stopped["terminal"]["disposition"] == "SAFETY_STOP"
        assert stopped["result"]["disposition"] == "OPTIMISE"
    assert store.decisions.replay(report["value_id"])["status"] == "AUSENTE"
    assert store.decisions.replay(report["value_id"], verified_owner_binding_sha256=BINDING) == report


def test_economic_window_and_compact_report_preserve_provenance_and_integer_cost(store):
    question = "Q-TOOLS-7"
    evidence = store.economic_cuts(cost=1_234_567, detail=True, version="producer-release")
    window = store.witness(
        "elapsed_window", question, campaign="campaign", origin="live", owner_binding_sha256=BINDING,
        started_at_utc=100, ended_at_utc=3_600_100,
    )
    report = store.decisions.publish(
        question, **SCOPE, **evidence, elapsed_window_cut=window, verified_owner_binding_sha256=BINDING,
        witness_sources={"elapsed_window": "independent"}, operator_rationale="Prefer witnessed downstream use",
    )
    econ = report["result"]["economics"]
    assert econ["accepted_work"] == 2
    assert econ["accepted_work_per_hour"] == 1
    assert econ["accepted_work_in_window"] == econ["used_work_in_window"] == 1
    assert econ["accepted_waves"] == econ["opus_turns_per_accepted_wave"] == 1
    assert econ["opus_turns_per_accepted_work"] == 0.5
    assert econ["review_fidelity_dispositions"] == {"replay-fidelity": 1}
    assert econ["revision_requests"] == econ["relaunches"] == 1
    assert econ["attempt_latency_ms"] == {"median": 150, "covered": 2}
    printed = render(report)
    assert "metered_spend_usd 2469134 [MEASURED]" in printed
    assert "Prefer witnessed downstream use" in printed
    assert "independent_accepted_work_window_missing" not in report["missing"]
    assert store.decisions.replay(report["value_id"])["status"] == "AUSENTE"


def test_lifecycle_uses_byte_ranges_and_reconciles_conflicts_before_campaign_filter(store):
    common = {"kind": "accepted", "campaign_id": "campaign", "accepter": "decision-owner",
              "acceptance_scope": "revision", "work_id": "work", "revision_id": "revision"}
    fields = dict.fromkeys((*common, "native_key", "attribution_grade", "coverage_status"), str)
    fields["effective_at_utc"] = (str, int)
    first = store.cut("first", "owner", LIFECYCLE_SCHEMA, fields, ("native_key",), [
        {**common, "native_key": "conflict"},
        {**common, "native_key": "partial", "attribution_grade": "partial", "coverage_status": "PARTIAL"},
        {**common, "native_key": "timestamp", "effective_at_utc": "invalid"},
    ])
    second = store.cut("second", "owner", LIFECYCLE_SCHEMA, fields, ("native_key",), [
        {key: value for key, value in {**common, "native_key": "conflict"}.items() if key != "campaign_id"}
    ])
    report = store.decisions.publish(
        "Q-TOOLS-7", **SCOPE, campaign="campaign", ingested_at_utc=250, lifecycle_cuts=[first, second],
        lifecycle_bindings={"first": "fixture", "second": "fixture"},
        authorized_accepters=[("campaign", "decision-owner")],
    )
    economy = report["result"]["economics"]
    assert economy["accepted_work"] is None
    coverage = economy["coverage"]
    assert len(coverage["conflicting_identities"]) == 1
    assert coverage["inexact_identities"] == 2
    assert {issue["reason"] for issue in coverage["lifecycle_issues"]} == {
        "lifecycle_attribution_inexact", "malformed_lifecycle_timestamp",
    }
    assert all(issue["coordinate"]["source_byte_range"] for issue in coverage["lifecycle_issues"])


def test_publish_reduces_once_and_cli_verify_replays_after_reindex(store, monkeypatch, capsys):
    reports = store.decisions
    original = pairs.summarize
    calls = []

    def summarize(*args, **kwargs):
        calls.append(args[0].digest)
        return original(*args, **kwargs)

    monkeypatch.setattr(pairs, "summarize", summarize)
    trial = store.trial(stopped=True)
    report = reports.publish(QUESTION, **SCOPE, trial=trial)
    assert calls == [trial[0]]
    for path in (store.reports, store.reports / "values", store.reports / "terminals"):
        assert stat.S_IMODE(path.stat().st_mode) == 0o700
    common = ["--archive", str(store.archive.root), "--reports", str(store.reports),
              "--trials", str(store.trials), "--max-cut-bytes", "100000", "--disk-reserve-bytes", "1"]
    store.archive.index.unlink()
    assert main(common + ["reindex"]) == 0
    capsys.readouterr()
    assert main(common + ["verify"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["reports"] == {"values": 1, "terminals": 1, "issues": []}
    edited = pairs.read(store.reports / "values", report["value_id"]).record(VALUE_SCHEMA)
    edited["numerator"] = 999
    drift = pairs.Seal(json.dumps(edited, sort_keys=True, separators=(",", ":")).encode("ascii"))
    # A correctly hashed value with altered results still fails deterministic replay.
    pairs.publish(store.reports / "values", drift)
    assert main(common + ["verify"]) == 2
    issues = json.loads(capsys.readouterr().out)["reports"]["issues"]
    assert issues == [{"group": "values", "digest": drift.digest, "reason": "invalid_seal_or_replay"}]
    terminal = store.reports / "terminals" / f"{report['terminal_id']}.json"
    terminal.write_text("{}")
    assert main(common + ["verify"]) == 2
    issues = json.loads(capsys.readouterr().out)["reports"]["issues"]
    assert {issue["group"] for issue in issues} == {"values", "terminals"}


def test_cli_publication_rejects_duplicate_and_oversize_input_and_merges_binding(store, monkeypatch, capsys):
    common = ["--archive", str(store.archive.root), "--reports", str(store.reports),
              "--trials", str(store.trials), "--max-cut-bytes", "100000", "--disk-reserve-bytes", "1"]
    for data in (
        b'{"cell":"x","cell":"y"}', b'{"mapping":{"key":null,"key":true}}',
        b'{"number":1e309}', b" " * (MAX_PUBLICATION_BYTES + 1),
    ):
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data)))
        with pytest.raises(SystemExit, match="2"):
            main(common + ["publish"])
    record = {"question_id": QUESTION, **SCOPE, "verified_owner_binding_sha256": BINDING}
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(json.dumps(record).encode())))
    assert main(common + ["--verified-owner-binding", BINDING, "publish"]) == 0
    assert json.loads(capsys.readouterr().out)["question"]["id"] == QUESTION
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(record)))
    with pytest.raises(SystemExit, match="2"):
        main(common + ["--verified-owner-binding", OUTPUT, "publish"])


def test_publication_rejects_symlink_and_public_directory(store):
    destination = store.root / "different"
    destination.mkdir(mode=0o700)
    store.reports.symlink_to(destination, target_is_directory=True)
    with pytest.raises(ValueError, match="directory"):
        store.decisions.publish(QUESTION, **SCOPE)
    assert not list(destination.iterdir())
    store.reports.unlink()
    store.reports.mkdir(mode=0o755)
    with pytest.raises(ValueError, match="permissions"):
        store.decisions.publish(QUESTION, **SCOPE)


@pytest.mark.parametrize("reducer", [LEGACY_REDUCER, "viewpoint.decision.v2"])
def test_legacy_report_preserves_coordinates_and_withdraws_exact_counts(store, reducer):
    reports = store.decisions
    current = reports.publish(QUESTION, **SCOPE, trial=store.trial())
    saved = pairs.read(store.reports / "values", current["value_id"]).record(VALUE_SCHEMA)
    saved["reducer"] = reducer
    legacy = pairs.Seal(json.dumps(saved, sort_keys=True, separators=(",", ":")).encode("ascii"))
    pairs.publish(store.reports / "values", legacy)
    result = reports.replay(legacy.digest, rows=True)
    assert result["status"] == "AUSENTE"
    assert "report_reducer_upgrade_required" in result["missing"]
    assert result["coordinates"] == saved["coordinates"]
    assert result["numerator"] == 0 and result["denominator"] == saved["denominator"]


# REWRITTEN from the w5 fix5 result and the recovered budget and trial contracts.
@pytest.mark.parametrize("cpu, work_extra_ns, full_extra_ns, issues", [
    pytest.param(60, 0, 0, (), id="owner-schedule"),
    pytest.param(83, 0, 0, ("main_scope_budget_exceeded",), id="scope-cpu"),
    pytest.param(10_001, 0, 0, ("main_scope_budget_exceeded", "main_interval_share_unqualified"),
                 id="interval-cpu"),
    pytest.param(60, 15_000, 0, ("main_interval_share_unqualified",), id="interval-wall"),
    pytest.param(60, 25_000, 0, ("main_goodput_budget_unqualified:work_goodput_loss_pct",
                                "main_interval_share_unqualified"), id="work-goodput"),
    pytest.param(60, 0, 27_500, ("main_goodput_budget_unqualified:full_goodput_loss_pct",), id="full-goodput"),
])
def test_disabled_observation_budget_uses_owner_schedule(store, cpu, work_extra_ns, full_extra_ns, issues):
    def adjust_windows(rows):
        for index, window in enumerate(rows["windows"]):
            if window.arm == "B":
                rows["windows"][index] = replace(
                    window,
                    work_end=replace(window.work_end, ns=window.work_end.ns + work_extra_ns),
                    workflow_end=replace(window.workflow_end, ns=window.workflow_end.ns + full_extra_ns),
                )

    live = {"origin": "live", "live_binding": BINDING, "scopes": 2}
    trial = store.trial(candidate_profile="disabled", collector_cpu_ns=cpu, adjust_rows=adjust_windows, **live)
    control = store.trial(name="control", mode="aa", **live)
    report = store.decisions.publish(
        QUESTION, **SCOPE, trial=trial, aa_trial=control, verified_owner_binding_sha256=BINDING,
    )
    result = report["result"]
    assert result["trial"]["live_workflow_verified"]
    assert result["trial"]["physical_overhead"]["budget_resolution"] == "UNDER_TARGET"
    assert set(result["trial"]["capture_budget_issues"]) == set(issues)
    assert set(report["missing"]) == set(issues)
    assert result["disposition"] == ("OPTIMISE" if issues else "INTEGRATE")


@pytest.mark.parametrize("custody_issues, drain_changes", [
    pytest.param(["capture_drain_disposition_disagrees"], {}, id="custody-issue"),
    pytest.param([], {"profile": "boundary"}, id="other-profile"),
    pytest.param([], {"disposition": "COMPLETE"}, id="wrong-disposition"),
    pytest.param([], {"offered": 1}, id="nonzero-offers"),
])
def test_disabled_observation_budget_requires_verified_denominator(store, custody_issues, drain_changes):
    live = {"origin": "live", "live_binding": BINDING, "scopes": 2}
    trial = store.trial(candidate_profile="disabled", **live)
    control = store.trial(name="control", mode="aa", **live)
    seals = tuple(pairs.read(store.trials, digest) for digest in trial)
    aa_seals = tuple(pairs.read(store.trials, digest) for digest in control)
    summary = pairs.summarize(
        *seals, aa_trial=aa_seals, archive=store.archive, verified_owner_binding_sha256=BINDING,
    ).record(pairs.SUMMARY)
    assert capture_budget_issues(summary) == ()

    # Isolate each budget predicate from the upstream custody and drain checks.
    candidate = next(arm for arm in summary["blocks"][0]["arms"] if arm["arm"] == "B")
    summary["custody_issues"] = custody_issues
    candidate["drain"].update(drain_changes)
    assert capture_budget_issues(summary) == ("main_scope_denominator_unverified",)


def test_disabled_observation_budget_requires_complete_workflow(store):
    def move_drain_past_workflow(rows):
        index = next(i for i, drain in enumerate(rows["drains"]) if drain.arm == "B")
        drain = rows["drains"][index]
        window = next(row for row in rows["windows"] if (row.block_id, row.arm) == (drain.block_id, drain.arm))
        rows["drains"][index] = replace(drain, closed=replace(window.workflow_end, ns=window.workflow_end.ns + 1))

    live = {"origin": "live", "live_binding": BINDING, "scopes": 2}
    trial = store.trial(candidate_profile="disabled", adjust_rows=move_drain_past_workflow, **live)
    control = store.trial(name="control", mode="aa", **live)
    report = store.decisions.publish(
        QUESTION, **SCOPE, trial=trial, aa_trial=control, verified_owner_binding_sha256=BINDING,
    )
    result = report["result"]
    assert result["trial"]["custody_issues"] == []
    assert result["trial"]["resolution"] == "INCOMPLETE_WORKFLOW"
    assert not result["trial"]["live_workflow_verified"]
    assert result["applicable_budget_resolution"] is None
    assert result["disposition"] == "OPTIMISE"


# REWRITTEN setup. The original w5 assertions resume at the replay assertion.
def test_republish_v3_reduces_retained_custody_and_preserves_previous_receipts(store, monkeypatch, capsys):
    reports = store.decisions
    trial = store.trial(origin="live", live_binding=BINDING)
    control = store.trial(name="control", mode="aa", origin="live", live_binding=BINDING)
    with monkeypatch.context() as patch:
        patch.setattr(decision, "REDUCER", "viewpoint.decision.v3")
        legacy = reports.publish(
            QUESTION, **SCOPE, trial=trial, aa_trial=control, verified_owner_binding_sha256=BINDING,
        )
    old_path = store.reports / "values" / f"{legacy['value_id']}.json"
    old_bytes = old_path.read_bytes()
    with pytest.raises(ValueError, match="verified live owner binding"):
        reports.republish_v3(legacy["value_id"])
    current = reports.republish_v3(legacy["value_id"], verified_owner_binding_sha256=BINDING)
    assert current["reducer"] == decision.V4_REDUCER
    assert current["value_id"] != legacy["value_id"]
    assert current["custody_value_id"] == legacy["custody_value_id"]
    assert current["input_digests"] == legacy["input_digests"]
    assert reports.replay(current["value_id"], rows=True, verified_owner_binding_sha256=BINDING) == current
    common = ["--archive", str(store.archive.root), "--reports", str(store.reports),
              "--trials", str(store.trials), "--max-cut-bytes", "100000", "--disk-reserve-bytes", "1",
              "--verified-owner-binding", BINDING]
    assert main(common + ["republish-v3", legacy["value_id"]]) == 0
    assert json.loads(capsys.readouterr().out) == current
    assert old_path.read_bytes() == old_bytes


def test_republish_v3_applies_current_safety_stop(store, monkeypatch):
    reports = store.decisions
    trial = store.trial(origin="live", live_binding=BINDING)
    control = store.trial(name="control", mode="aa", origin="live", live_binding=BINDING)
    source = "supervisor"
    initial_cut = store.supervisor_cut([], source=source)
    options = dict(SCOPE, trial=trial, aa_trial=control, safety_sources=[source],
                   verified_owner_binding_sha256=BINDING)
    with monkeypatch.context() as patch:
        patch.setattr(decision, "REDUCER", "viewpoint.decision.v3")
        legacy = reports.publish(QUESTION, **options, safety_cuts=[initial_cut])
    old_path = store.reports / "values" / f"{legacy['value_id']}.json"
    old_bytes = old_path.read_bytes()
    assert legacy["status"] == "REPLAYED"
    assert legacy["result"]["disposition"] == "INTEGRATE"
    assert legacy["terminal"] is None

    with Witness(store.root / "supervisor.sqlite3", owner="owner", observer="observer",
                 clock_domain="test", clock_ns=lambda: 20, max_capacity_age_ns=5) as witness:
        witness.stop("owner", reason="PARADA", trigger_ns=15)
        (stop,) = [row for row in witness.journal() if row["kind"] == "stop"]
    policy = store.policies[source]
    cursor = store.archive.cursor(source, "export")
    with policy.path.open("a", encoding="utf-8") as export:
        export.write(json.dumps({key: value for key, value in stop.items() if key in policy.fields}) + "\n")
    publication = store.archive.publish_cut(source, "export", start_offset=cursor["end_offset"], mandatory=True)
    assert publication["manifest"]["status"] == "CLOSED"
    stop_cut = publication["cut_id"]

    # A fresh reduction proves the stop is valid for the same decision scope.
    stopped = reports.publish(QUESTION, **options, safety_cuts=[initial_cut, stop_cut])
    assert stopped["status"] == "STOPPED"
    assert stopped["terminal"]["witnesses"][0]["coordinate"]["cut_id"] == stop_cut

    current = reports.republish_v3(legacy["value_id"], verified_owner_binding_sha256=BINDING)
    assert current["reducer"] == decision.V4_REDUCER
    assert current["status"] == "STOPPED"
    assert current["result"]["disposition"] == "OPTIMISE"
    assert "owner_stop" in current["missing"]
    assert current["terminal"]["disposition"] == "SAFETY_STOP"
    assert current["terminal"]["witnesses"][0]["reason"] == "PARADA"
    assert current["terminal"]["witnesses"][0]["coordinate"]["cut_id"] == stop_cut
    assert current["custody_value_id"] != legacy["custody_value_id"]
    assert stop_cut in store.archive.replay(current["custody_value_id"])["parent_cuts"]
    assert current["terminal"]["custody_value_id"] == current["custody_value_id"]
    assert old_path.read_bytes() == old_bytes


@pytest.mark.parametrize("missing", ["custody_value", "source_object", "trial_seal"])
def test_republish_v3_withholds_current_status_when_required_parent_is_missing(store, monkeypatch, missing):
    reports = store.decisions
    trial = store.trial()
    with monkeypatch.context() as patch:
        patch.setattr(decision, "REDUCER", "viewpoint.decision.v3")
        legacy = reports.publish(QUESTION, **SCOPE, trial=trial)
    if missing == "trial_seal":
        (store.trials / f"{trial[0]}.json").unlink()
    elif missing == "custody_value":
        (store.archive.values / f"{legacy['custody_value_id']}.json").unlink()
    else:
        store.archive.record_expiry(legacy["input_digests"][0]["digest"])
    result = reports.republish_v3(legacy["value_id"])
    assert result["status"] == "AUSENTE" and result["result"] is None
    assert [path.stem for path in (store.reports / "values").glob("*.json")] == [legacy["value_id"]]


def test_verify_holds_live_report_after_new_cut_in_its_safety_journal(store):
    reports = store.decisions
    source = "supervisor"
    initial = store.supervisor_cut([], source=source)
    options = dict(SCOPE, trial=store.trial(origin="live", live_binding=BINDING),
                   aa_trial=store.trial(name="control", mode="aa", origin="live", live_binding=BINDING),
                   safety_sources=[source], verified_owner_binding_sha256=BINDING)
    report = reports.publish(QUESTION, **options, safety_cuts=[initial])
    assert report["result"]["disposition"] == "INTEGRATE"
    assert reports.verify(verified_owner_binding_sha256=BINDING)["status"] == "COMPLETE"

    with Witness(store.root / "supervisor.sqlite3", owner="owner", observer="observer",
                 clock_domain="test", clock_ns=lambda: 20, max_capacity_age_ns=5) as witness:
        witness.stop("owner", reason="PARADA", trigger_ns=15)
        (stop,) = [row for row in witness.journal() if row["kind"] == "stop"]
    store.supervisor_cut([stop], source="unrelated")
    policy = store.policies[source]
    policy.path.write_text(json.dumps({key: stop[key] for key in policy.fields if key in stop}) + "\n")
    store.archive.publish_cut(source, "unrelated-generation")
    assert reports.verify(verified_owner_binding_sha256=BINDING)["status"] == "COMPLETE"

    later = store.archive.publish_cut(source, "export", mandatory=True)["cut_id"]
    stopped = reports.publish(QUESTION, **options, safety_cuts=[initial, later])
    assert stopped["status"] == "STOPPED"
    assert stopped["terminal"]["disposition"] == "SAFETY_STOP"
    assert reports.replay(report["value_id"], verified_owner_binding_sha256=BINDING) == report
    verification = reports.verify(verified_owner_binding_sha256=BINDING)
    assert verification["status"] == "PARTIAL"
    assert verification["reports"]["issues"] == [
        {"group": "values", "digest": report["value_id"], "reason": "safety_selection_stale"}
    ]


def test_verify_reports_interrupted_stop_publication_until_retry(store, monkeypatch):
    reports = store.decisions
    stop = {"kind": "stop", "seq": 0, "attempt_id": None, "reason": "PARADA",
            "trigger_ns": 10, "observed_ns": 11, "admission_closed_ns": 12}
    cut = store.supervisor_cut([stop])
    options = dict(SCOPE, safety_cuts=[cut], safety_sources=["supervisor"])
    publish = pairs.publish
    pending = {}

    def interrupt(directory, seal):
        if directory.name == "values":
            pending.update(value_id=seal.digest, terminal_id=seal.record()["terminal_id"])
            raise InterruptedError("after terminal publication")
        return publish(directory, seal)

    with monkeypatch.context() as patch:
        patch.setattr(pairs, "publish", interrupt)
        with pytest.raises(InterruptedError, match="after terminal publication"):
            reports.publish(QUESTION, **options)

    terminal_id = pending["terminal_id"]
    terminal = pairs.read(reports.directory / "terminals", terminal_id).record(TERMINAL_SCHEMA)
    assert terminal["disposition"] == "SAFETY_STOP"
    interrupted = reports.verify()
    retried = reports.publish(QUESTION, **options)
    assert retried["value_id"] == pending["value_id"]
    assert retried["terminal_id"] == terminal_id
    assert reports.verify()["status"] == "COMPLETE"
    assert interrupted["status"] == "PARTIAL"
    assert interrupted["reports"]["issues"] == [
        {"group": "terminals", "digest": terminal_id, "reason": "report_publication_pending"}
    ]


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP F02: Verification overlooks an acknowledged missing report")
def test_gap_f02_verify_against_acknowledged_report_inventory(store):
    reports = store.decisions
    original = reports.publish(QUESTION, **SCOPE, trial=store.trial())
    value_id = original["value_id"]
    inventory = store.root / "acknowledged-reports.json"
    inventory.write_text(json.dumps([value_id]), encoding="utf-8")
    assert reports.verify()["status"] == "COMPLETE"

    seal = reports.directory / "values" / f"{value_id}.json"
    saved = seal.read_bytes()
    seal.unlink()
    incomplete = store.decisions.verify()
    try:
        replay_status = reports.replay(value_id)["status"]
    except FileNotFoundError:
        replay_status = "AUSENTE"
    seal.write_bytes(saved)

    assert replay_status == "AUSENTE"
    assert reports.replay(value_id) == original
    assert reports.verify()["status"] == "COMPLETE"
    assert incomplete["status"] == "PARTIAL"
    assert {issue["digest"] for issue in incomplete["reports"]["issues"]} == set(
        json.loads(inventory.read_text(encoding="utf-8"))
    )


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP F03: An older restore loses an acknowledged revocation")
def test_gap_f03_revocation_survives_older_restore(store):
    reports = store.decisions
    trial = store.trial()
    first = reports.publish(QUESTION, **SCOPE, trial=trial)
    second = reports.publish(QUESTION, **{**SCOPE, "version": "v2"}, trial=trial)
    unrelated = reports.publish(QUESTION, **SCOPE, trial=store.trial(name="unrelated"))
    value_ids = [report["value_id"] for report in (first, second, unrelated)]
    assert len(set(value_ids)) == len(value_ids)

    archive = store.archive
    digest = reports.replay(first["value_id"], rows=True)["coordinates"][0]["digest"]
    marker = archive.expired / f"{digest}.json"
    assert not marker.exists()
    assert [reports.replay(value_id)["status"] for value_id in value_ids] == ["REPLAYED"] * 3

    archive.record_expiry(digest)
    assert [reports.replay(value_id)["status"] for value_id in value_ids] == [
        "AUSENTE", "AUSENTE", "REPLAYED",
    ]

    # Restore the pre-expiry state of the local store. The evidence bytes were retained.
    marker.unlink()
    reopened = store.decisions
    assert [reopened.replay(value_id)["status"] for value_id in value_ids] == [
        "AUSENTE", "AUSENTE", "REPLAYED",
    ]


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP F05: Republication has no independent run identity")
def test_gap_f05_publication_identity_is_independent_run_identity(store):
    reports = store.decisions
    trial = store.trial()
    first = reports.publish(QUESTION, **SCOPE, trial=trial)
    retry = reports.publish(QUESTION, **SCOPE, trial=trial)
    revised = reports.publish(QUESTION, **{**SCOPE, "version": "v2"}, trial=trial)
    other_trial = store.trial(name="separate-acquisition")
    acquired_again = reports.publish(QUESTION, **SCOPE, trial=other_trial)

    assert retry["value_id"] == first["value_id"]
    assert first["parameters"]["trial"] == revised["parameters"]["trial"] == list(trial)
    assert revised["result"] == first["result"]
    assert revised["denominator"] == first["denominator"]
    assert other_trial != trial
    assert acquired_again["parameters"]["trial"] == list(other_trial)

    # The publication ID is the only exposed identity until there is a separate run ID.
    first_run = first.get("run_id", first["value_id"])
    assert acquired_again.get("run_id", acquired_again["value_id"]) != first_run
    assert revised.get("run_id", revised["value_id"]) == first_run


@pytest.mark.xfail(strict=True, reason="DESIGN_GAP F08: A/A evidence can qualify a later admission window")
def test_gap_f08_aa_floor_requires_same_admission_window(store):
    def shift_to_current_window(rows):
        for group in rows.values():
            for index, row in enumerate(group):
                ticks = {
                    field: replace(tick, ns=tick.ns + 120_000_000_000)
                    for field, tick in vars(row).items()
                    if isinstance(tick, pairs.Tick)
                }
                group[index] = replace(row, **ticks)

    live = {"origin": "live", "live_binding": BINDING}
    earlier = store.trial(name="older-window-aa", mode="aa", **live)
    trial = store.trial(name="current-window-trial", adjust_rows=shift_to_current_window, **live)
    control = store.trial(name="current-window-aa", mode="aa", adjust_rows=shift_to_current_window, **live)
    reports = store.decisions
    options = dict(SCOPE, trial=trial, verified_owner_binding_sha256=BINDING)

    without_comparator = reports.publish(QUESTION, **options)
    contemporaneous = reports.publish(QUESTION, **options, aa_trial=control)
    stale = reports.publish(QUESTION, **options, aa_trial=earlier)

    assert without_comparator["result"]["disposition"] == "OPTIMISE"
    assert contemporaneous["result"]["disposition"] == "INTEGRATE"
    assert stale["result"]["disposition"] == without_comparator["result"]["disposition"]


def _reuse_lease_within_trial(proof):
    for block in proof["blocks"]:
        block["lease_id"] = "shared-lease"
    proof["independent_leases"] = ["shared-lease"]


@pytest.mark.parametrize("unit,shared,reason", [
    ("lease", False, None),
    ("reset_block", True, "unproved_lease_independence"),
    ("lease", True, "unproved_lease_reset"),
    ("unregistered", False, "invalid_stat_registration"),
])
def test_v5_stat_authority_binds_replication_and_refuses_pseudoreplication(v5_store, unit, shared, reason):
    def adjust(proof):
        proof["replication_unit"] = unit
        if shared:
            _reuse_lease_within_trial(proof)

    live = {"origin": "live", "live_binding": BINDING, "qualified_stat": True}
    trial = v5_store.trial(adjust_stat=adjust, **live)
    control = v5_store.trial(name="control", mode="aa", aa_resolution_ns=5, **live)
    report = v5_store.decisions.publish(QUESTION, **SCOPE, trial=trial, aa_trial=control,
                                       verified_owner_binding_sha256=BINDING)
    trial_result = report["result"]["trial"]
    if reason is None:
        assert trial_result["custody_issues"] == []
        assert len(trial_result["stat_authority"]["unit_ids"]) == 10
    else:
        assert trial_result["custody_issues"] == sorted([reason, "matched_aa_stat_authority_missing"])
    assert_v5_report_reopens(v5_store, report)


@pytest.mark.parametrize("fault,reason", [
    ("physical", "physical_capture_reused_by_aa"),
    ("clock", "aa_stat_clock_mismatch"),
    ("lease", "lease_reused_by_aa"),
    ("authority", "aa_stat_authority_mismatch"),
])
def test_v5_refuses_aa_cross_trial_stat_custody(v5_store, fault, reason):
    live = {"origin": "live", "live_binding": BINDING, "qualified_stat": True}
    candidate = v5_store.trial(**live)

    def adjust(proof):
        if fault == "physical":
            for capture in proof["captures"]:
                capture["physical_id"][1] = "process-tested"
        elif fault == "clock":
            proof["clock"][2] = "another-namespace"
        elif fault == "lease":
            for index, block in enumerate(proof["blocks"]):
                block["lease_id"] = f"lease-tested{index}"
            proof["independent_leases"] = [row["lease_id"] for row in proof["blocks"]]

    authority = "stat-authority-2" if fault == "authority" else "stat-authority"
    control = v5_store.trial(name="control", mode="aa", aa_resolution_ns=5, adjust_stat=adjust,
                             stat_authority_id=authority, **live)
    report = v5_store.decisions.publish(QUESTION, **SCOPE, trial=candidate, aa_trial=control,
                                       verified_owner_binding_sha256=BINDING)
    assert report["result"]["trial"]["custody_issues"] == [reason]
    assert report["result"]["trial"]["noise_floor"] is None
    assert report["result"]["disposition"] == "OPTIMISE"
    assert_v5_report_reopens(v5_store, report)


def _v5_window_report(store, evidence, *, producer="independent", bound=True, window=True, live=False,
                      roster=("logical-work",), **inventory_overrides):
    question = "Q-TOOLS-7"
    sources = {key: adapters.SourceBinding(**binding) for key, binding in evidence["upstream_bindings"].items()}
    reads = adapters.read_upstream(store.archive, evidence["upstream_cuts"], bindings=sources,
                                   ingested_at_utc=evidence["ingested_at_utc"])
    clocks = {"origin": "live" if live else "fixture", "started_at_utc": 100, "ended_at_utc": 250}
    if live:
        clocks["owner_binding_sha256"] = BINDING
    elapsed = store.witness("elapsed_window", question, campaign="campaign", **clocks) if window else None
    inventory = {"kind": "economics_inventory", "question_id": question, "cell": SCOPE["cell"],
                 "version": SCOPE["version"], "campaign": "campaign", **clocks,
                 "billed_event_ids": sorted(reads.attempt_event_ids), "packs": [], **inventory_overrides}
    if roster is not None:
        inventory["offered_work_ids"] = list(roster)
    grammar = {key: type(value) if type(value) is not list else [str] for key, value in inventory.items()}
    cut = store.cut("inventory", producer, WITNESS_SCHEMA, grammar, ("kind",), [inventory])
    return store.decisions.publish(
        question, **SCOPE, **evidence, elapsed_window_cut=elapsed, economics_inventory_cut=cut,
        witness_sources={"elapsed_window": "independent", **({"inventory": producer} if bound else {})},
        verified_owner_binding_sha256=BINDING if live else None,
    )


@pytest.mark.parametrize("variant", [
    {"cost_micro_usd": 9}, {"outcome": "running"}, {"outcome": "pending"}, {"launched": False},
])
def test_v5_reports_conflicting_billed_identity_in_normal_publication(v5_store, variant):
    def conflict(attempts):
        attempts[-1].update(variant)

    evidence = v5_store.economic_cuts(cost=7, attempt_times=(101, 102), adjust_attempts=conflict)
    report = _v5_window_report(v5_store, evidence)
    assert "billed_attempt_identity_conflict" in report["missing"]
    assert "billed_attempt_window_membership_unverified" not in report["missing"]
    coverage = report["result"]["economics"]["coverage"]
    assert coverage["billed_attempts_in_window"] == coverage["attempts"] == 1
    assert coverage["observed_billed_attempts_outside_window"] == 0
    assert report["result"]["economics"]["total_comparable_cost_micro_usd"] is None


@pytest.mark.parametrize("fault", ["untimed", "partial"])
def test_v5_unknown_billing_timestamp_is_not_counted_outside_window(v5_store, fault):
    def adjust(attempts):
        if fault == "untimed":
            attempts[1].pop("t_end_ms")
        else:
            attempts[1]["outcome"] = "running"

    evidence = v5_store.economic_cuts(cost=7, attempt_times=(101, 102), adjust_attempts=adjust)
    report = _v5_window_report(v5_store, evidence)
    coverage = report["result"]["economics"]["coverage"]
    assert coverage["billed_attempts_in_window"] == 1
    assert coverage["observed_billed_attempts_outside_window"] == 0
    assert "billed_attempt_window_membership_unverified" in report["missing"]


def test_v5_window_cost_retains_pico_remainders_through_division(v5_store):
    def adjust(attempts):
        for row in attempts:
            row["cost_rem_pico"] = 250_000 if row["attempt"] == 1 else 500_000

    def distinguish_work(lifecycle):
        lifecycle[0]["work_id"] = "another-work"

    evidence = v5_store.economic_cuts(cost=7, attempt_times=(101, 102), adjust_attempts=adjust,
                                     adjust_lifecycle=distinguish_work)
    report = _v5_window_report(v5_store, evidence, roster=("logical-work", "another-work"))
    econ = report["result"]["economics"]
    assert econ["accepted_work_in_window"] == 2
    assert econ["total_comparable_cost_micro_usd"] == {"numerator": 59, "denominator": 4}
    assert econ["cost_per_accepted_micro_usd"] == {"numerator": 59, "denominator": 8}
    assert v5_store.decisions.replay(report["value_id"]) == report


@pytest.mark.parametrize("parent", ["stat_cut", "economics_inventory_cut"])
def test_v5_replay_withdraws_on_stat_or_economics_parent_expiry(v5_store, parent):
    reports = v5_store.decisions
    if parent == "stat_cut":
        trial = v5_store.trial(qualified_stat=True)
        cut_id = pairs.read(v5_store.trials, trial[2]).record(pairs.EVIDENCE)["stat_cut"]
        report = reports.publish(QUESTION, **SCOPE, trial=trial)
    else:
        evidence = v5_store.economic_cuts(cost=7, attempt_times=(101, 102))
        report = _v5_window_report(v5_store, evidence)
        cut_id = report["parameters"][parent]
    value = reports.replay(report["value_id"], rows=True)
    assert cut_id in {row["cut_id"] for row in value["coordinates"]}
    coordinate = next(row for row in value["coordinates"] if row["cut_id"] == cut_id)
    v5_store.archive.record_expiry(coordinate["digest"])
    v5_store.archive.reindex()
    withdrawn = reports.replay(report["value_id"], rows=True)
    assert withdrawn["coordinates"] == value["coordinates"]
    assert withdrawn["status"] == "AUSENTE"
    assert withdrawn["result"] is None
    assert "custody_parent_unavailable" in withdrawn["missing"]


@pytest.mark.parametrize("same_work", [True, False])
def test_v5_downstream_coverage_uses_accepted_revisions_in_window(v5_store, same_work):
    def make_outside(lifecycle):
        outside = next(row for row in lifecycle if row["native_key"] == "accept:initial")
        outside["effective_at_utc"] = 50
        if same_work:
            used = next(row for row in lifecycle if row["native_key"] == "use:retry")
            used["revision_id"] = "initial"
        else:
            outside["work_id"] = "older-work"

    evidence = v5_store.economic_cuts(cost=7, attempt_times=(101, 102), adjust_lifecycle=make_outside)
    report = _v5_window_report(v5_store, evidence)
    econ = report["result"]["economics"]
    assert econ["accepted_work_in_window"] == 1
    assert econ["used_work_in_window"] == (0 if same_work else 1)
    assert econ["cost_per_used_micro_usd"] == (None if same_work else 14)
    assert ("downstream_consumption_coverage_missing" in report["missing"]) is same_work


@pytest.mark.parametrize("kind", ["advice", "thread_overlap", "upgraded"])
def test_v5_unrelated_partial_evidence_does_not_hide_exact_window_cost(v5_store, kind):
    evidence = v5_store.economic_cuts(cost=7, attempt_times=(101, 102))

    def add(source, schema, row, key, *, exact_field=None):
        evidence["upstream_cuts"].append(v5_store.cut(
            source, "newton-py", schema, {name: type(value) for name, value in row.items()},
            (key,), [row], exact_field=exact_field,
        ))
        evidence["upstream_bindings"][source] = {"producer_version": "fixture", "campaign_id": "campaign"}

    if kind == "advice":
        add("advice", "newton-py-advice/v1", {"sid": "s"}, "sid")
    elif kind == "thread_overlap":
        add("overlap", "newton.call/v1", {"row_id": "call", "session": "s"}, "row_id")
    else:
        row = {"row_id": "call", "dispatch_key": "dispatch", "wave_id": "wave",
               "slot_id": "slot", "attempt": 1, "attribution": "PARTIAL"}
        add("partial", "newton.call/v1", row, "row_id", exact_field="attribution")
        add("exact", "newton.call/v1", row, "row_id")
    report = _v5_window_report(v5_store, evidence)
    econ = report["result"]["economics"]
    assert econ["coverage"]["inexact_identities"] == 1
    assert econ["total_comparable_cost_micro_usd"] == 14
    assert "complete_comparable_window_cost_missing" not in report["missing"]


@pytest.mark.parametrize("options", [
    {"producer": "decision-owner"}, {"bound": False}, {"cell": "foreign"},
    {"ended_at_utc": 249}, {"live": True, "owner_binding_sha256": "1" * 64}, {"window": False},
])
def test_v5_present_unverified_inventory_gets_specific_diagnostic(v5_store, options):
    evidence = v5_store.economic_cuts(cost=7, attempt_times=(101, 102))
    report = _v5_window_report(v5_store, evidence, **options)
    assert "economics_inventory_witness_unverified" in report["missing"]
    assert "sealed_billing_inventory_missing" not in report["missing"]
    assert report["result"]["economics"]["total_comparable_cost_micro_usd"] is None


@pytest.mark.parametrize("roster,issue", [
    (None, "sealed_offered_work_roster_missing_or_invalid"),
    (("another-work",), "accepted_work_outside_roster"),
])
def test_v5_offered_roster_guards_window_denominator(v5_store, roster, issue):
    evidence = v5_store.economic_cuts(cost=7, attempt_times=(101, 102))
    report = _v5_window_report(v5_store, evidence, roster=roster)
    assert issue in report["missing"]
    assert "accepted_work_coverage_missing" in report["missing"]
    assert "downstream_consumption_coverage_missing" in report["missing"]
    assert report["result"]["economics"]["accepted_work_in_window"] is None
    assert report["result"]["economics"]["cost_per_accepted_micro_usd"] is None


@pytest.mark.parametrize("omit", [False, True])
def test_v5_acceptance_with_missing_identity_invalidates_window_denominator(v5_store, omit):
    def invalid_identity(rows):
        row = next(row for row in rows if row["native_key"] == "accept:retry")
        row["work_id"] = None
        if omit:
            del row["work_id"]

    evidence = v5_store.economic_cuts(cost=7, attempt_times=(101, 102), adjust_lifecycle=invalid_identity)
    report = _v5_window_report(v5_store, evidence)
    econ = report["result"]["economics"]
    assert "accepted_work_identity_unverified" in report["missing"]
    assert "accepted_work_outside_roster" not in report["missing"]
    assert econ["accepted_work"] == 1
    assert econ["accepted_work_in_window"] is None
    assert econ["cost_per_accepted_micro_usd"] is None


@pytest.mark.parametrize("binding", ["matched", "wrong", "omitted"])
def test_v5_fixture_comparison_binds_aa_registration(v5_store, binding):
    question = "Q-MAIN-1"
    trial = v5_store.trial(question=question)
    control = v5_store.trial(name="control", mode="aa", question=question)
    aa_field = {} if binding == "omitted" else {
        "matched_aa_registration_sha256": control[0] if binding == "matched" else trial[0],
    }
    comparison = v5_store.witness(
        "comparison", question, registration_sha256=trial[0], endpoint="verified_frame_release",
        unit="ns", direction="lower", baseline=100, candidate=98, effect_low=-2, effect_high=-2,
        matched_aa_floor=1, parity=True, **aa_field,
    )
    report = v5_store.decisions.publish(
        question, **SCOPE, trial=trial, aa_trial=control, comparison_cut=comparison,
        witness_sources={"comparison": "independent"},
    )
    assert (report["result"]["comparison"] is not None) is (binding == "matched")
    assert ("comparison_witness_unverified" in report["missing"]) is (binding != "matched")


@pytest.mark.parametrize("candidate_stat,control_stat", [(True, False), (False, True), (True, True)])
def test_v5_fixture_stat_authority_must_cover_both_trials(v5_store, candidate_stat, control_stat):
    candidate = v5_store.trial(qualified_stat=candidate_stat)
    control = v5_store.trial(name="control", mode="aa", qualified_stat=control_stat)
    report = v5_store.decisions.publish(QUESTION, **SCOPE, trial=candidate, aa_trial=control)
    issues = [] if candidate_stat == control_stat else ["matched_aa_stat_authority_missing"]
    assert report["result"]["trial"]["custody_issues"] == issues


@pytest.mark.parametrize("local,pooled,clock_resolution,budget_breach,expected", [
    (19, 20, None, False, False), (20, 20, None, False, False), (21, 0, None, False, True),
    (21, 30, 21, False, False), (22, 0, 21, False, True),
    (19, 50, None, False, False), (21, 50, None, False, True), (19, 0, None, True, True),
])
def test_v5_product_harm_uses_its_own_stratum_and_clock_resolution(
    local, pooled, clock_resolution, budget_breach, expected,
):
    def ci(a, b):
        return {"tail_delta_ns": {"interval": [a, b]}}

    quiet = {"intervals": ci(0, 0)}
    loaded = {"intervals": ci(local, local)}
    budget = 3 if budget_breach else 0
    intervals = {**ci(pooled, pooled), **{key: {"interval": [budget, budget]} for key in pairs.BUDGET_METRICS}}
    summary = {
        "design": {"baseline_id": "baseline", "candidate_id": "candidate",
                   "aa_resolution_ns": clock_resolution, "max_overhead_pct": 3},
        "live_workflow_verified": True,
        "resolution": "EXCEEDS_TARGET" if pooled >= 50 or budget_breach else "UNDER_TARGET",
        "attrition_sensitivity": {},
        "noise_floor": {"bounds": ci(0, 0), "resolution_ns": None,
                        "by_stratum": {"quiet": ci(0, 0), "loaded": ci(-20, 20)}},
        "intervals": intervals, "by_stratum": {"quiet": quiet, "loaded": loaded},
    }
    assert decision._product_rules_out_candidate(summary, floor_only=True) is expected
