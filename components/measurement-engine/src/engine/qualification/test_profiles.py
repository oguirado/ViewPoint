from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from fractions import Fraction
from hashlib import sha256
import json
from threading import Event, Lock

import pytest

from engine.agent import test_episodes
from engine.lifecycle import stages as lifecycle, test_stages as lifecycle_fixtures
from engine.movement import boundaries as movement, test_boundaries
from engine.observation import stages as observation, test_stages as observation_fixtures
from engine.qualification import profiles as qual
from engine.custody.archive import ExportPolicy
from engine.report.test_decision import BINDING, HOST, ORACLE, SCOPE, STOP, TRIAL_FIELDS, WORK, Store
from engine.safety.witness import AdmissionClosed, EvidenceRejected, RAM_FLOOR_BYTES, SCHEMA as SAFETY_SCHEMA, Witness
from engine.upstream.test_adapters import FixtureStore, receipt
from engine.trials import pairs, test_pairs

REVISION = "8ddf13b7c0bae74ca2f4ad05b801c0b65b4cfcfb"
TREE = "53a273ba7ed772bfcfda926174fa5fc386e0552e"
WITNESS = "independent-runtime"
OWNER = "decision-owner"


def plan(slots=(), **changes):
    return replace(qual.Plan(SCOPE["cell"], OWNER, REVISION, TREE, WORK, HOST, ORACLE, STOP, WITNESS,
                             "boundary", 0.5, 0.2, tuple(slots)), **changes)


def coordinate(value):
    return qual.Source(sha256(value.encode()).hexdigest(), 1)


def slot(attempt, question, profile, *, stratum="ordinary", selected=True, mixed=False, **changes):
    return qual.Slot(attempt, question, profile, f"producer-{profile}", stratum, selected, mixed, **changes)


def terminal(row, *, start=100, finish=200, outcome="completed", origin="fixture"):
    return qual.Terminal(row.attempt_id, row.profile, WITNESS, origin, "timer-boot", start - 5,
                         start, finish, outcome, coordinate(f"outer-{row.attempt_id}"))


def capture(row, parents=None, *, origin="fixture", grade="exact", verified=True):
    return qual.ReplayRow(row.attempt_id, row.profile, row.producer, origin, grade,
                          parents or (coordinate(f"capture-{row.attempt_id}"),), verified=verified)


def window(scope, *, origin="fixture"):
    return qual.MixedWindow(scope.digest, WITNESS, origin, "timer-boot", 0, 250, 300,
                            coordinate("mixed-window"))


def baseline(scope):
    return qual.VerifiedBaseline(OWNER, REVISION, TREE, scope.digest, BINDING)


def upstream_sources(root):
    root.mkdir()
    store = FixtureStore(root)
    store.swarm("receipts", [receipt()])
    store.newton("calls", [{"row_id": "r1", "session": "thread-a",
                             "timestamp": "1970-01-01T00:00:00Z", "wall_ms": 1,
                             "dispatch_key": "dispatch-a", "wave_id": "wave", "slot_id": "slot",
                             "attempt": 1}])
    launch = {"key": "dispatch-a", "wave": "logical", "pack": {"sha256": "a" * 64},
              "strategy_sha256": "b" * 64}
    store.register("launches", "strategy", "rumbo.launch.v1", ("key",),
                   {"key": str, "wave": str, "pack": {"sha256": str}, "strategy_sha256": str},
                   [launch])
    store.register("memory", "memory", "mem.unit.v2", ("id",),
                   {"id": str, "status": str, "born_seq": int, "sync_generation": str,
                    "journal_anchor": str},
                   [{"id": "unit-a", "born_seq": 4, "status": "active",
                     "sync_generation": "mem-gen", "journal_anchor": "journal-a"}])
    initial = store.read()
    store.archive.reindex()
    assert not initial.issues and store.read() == initial
    sources = {}
    for event in initial.events:
        assert event.exact
        row = event.as_dict()
        sources[row["producer"]] = qual.Source(row["source_digest"], row["source_line"])
    return sources


def safety_and_custody_sources(root):
    root.mkdir()
    store = Store(root)
    with Witness(root / "supervisor.sqlite3", owner="owner", observer="observer", clock_domain="timer",
                 clock_ns=lambda: 20, max_capacity_age_ns=5) as witness:
        witness.stop("owner", reason="PARADA", trigger_ns=15)
        (stop,) = [row for row in witness.journal() if row["kind"] == "stop"]
    fields = {"seq": int, "kind": str, "attempt_id": type(None), "reason": str,
              "trigger_ns": int, "observed_ns": int, "admission_closed_ns": int, "clock_domain": str,
              "min_available_bytes": (int, type(None))}
    stop = {key: stop[key] for key in fields}
    cut = store.cut("supervisor", "owner", SAFETY_SCHEMA, fields, ("seq",), [stop])
    result = store.decisions.publish("Q-MAIN-10", **SCOPE, safety_cuts=[cut], safety_sources=["supervisor"])
    store.archive.reindex()
    replayed = store.decisions.replay(result["value_id"])
    assert replayed["terminal"]["disposition"] == "SAFETY_STOP"
    coord = replayed["terminal"]["witnesses"][0]["coordinate"]
    assert store.archive.row(coord["digest"], coord["line"])["row"] == stop
    return qual.Source(coord["digest"], coord["line"])


def test_each_registered_question_takes_a_distinct_fixture_or_missing_input_route(tmp_path):
    rows = []
    captures = []
    lifecycle_by_question = {
        "Q-MAIN-2": [lifecycle_fixtures.CAPSULE],
        "Q-MAIN-3": [lifecycle_fixtures.PACKAGED],
        "Q-MAIN-4": [lifecycle_fixtures.PACKAGED, lifecycle_fixtures.GRAPHICAL,
                     lifecycle_fixtures.COMMAND],
        "Q-MAIN-5": [lifecycle_fixtures.CHECKPOINT],
        "Q-MAIN-6": [lifecycle_fixtures.SSH],
    }
    assignments, boundaries = [], []
    for question, cohorts in lifecycle_by_question.items():
        for cohort in cohorts:
            scheduled = slot(f"{question}-{cohort.profile}", question, cohort.profile,
                             mixed=cohort.profile == "capsule")
            rows.append(scheduled)
            assigned = lifecycle_fixtures.plan(cohort, scheduled.attempt_id)
            assignments.append(assigned)
            boundaries.extend(lifecycle_fixtures.trace(assigned).values())
    lifecycle_rows = lifecycle.reconcile(assignments, boundaries).attempts
    for scheduled in rows:
        replayed = lifecycle_rows[scheduled.attempt_id]
        assert replayed.verified_success and replayed.settled
        captures.append(capture(scheduled, tuple(qual.Source(p.digest, p.line) for p in replayed.parents)))

    for question, factory in (
        ("Q-MAIN-1", observation_fixtures.protected), ("Q-3D-1", observation_fixtures.rendered),
        ("Q-TOOLS-1", observation_fixtures.pooled),
    ):
        assignment, receipt = factory(question)
        replayed, = observation.replay([assignment], [receipt]).attempts
        assert replayed.verified
        scheduled = slot(question, question, assignment.profile.path.value, mixed=question == "Q-MAIN-1")
        rows.append(scheduled)
        captures.append(capture(scheduled, tuple(qual.Source(p.digest, p.line) for p in replayed.parents)))

    (tmp_path / "agent").mkdir()
    agent, = test_episodes.run(tmp_path / "agent", test_episodes.fixture_rows()).episodes
    assert agent.disposition == "VERIFIED"
    scheduled = slot(agent.attempt_id, "Q-REA-1", "agent")
    rows.append(scheduled)
    captures.append(capture(scheduled, tuple(qual.Source(p["digest"], p["line"]) for p in agent.coordinates)))

    move = test_boundaries.trial()
    replayed = movement.replay(move, test_boundaries.cut_for(move))
    assert replayed.disposition == "VERIFIED"
    scheduled = slot(move.attempt, "Q-TOOLS-3", "movement")
    rows.append(scheduled)
    captures.append(capture(scheduled, tuple(qual.Source(p.digest, p.line) for p in replayed.sources)))

    for name, source in upstream_sources(tmp_path / "upstream").items():
        scheduled = slot(f"fixture-{name}", "Q-TOOLS-7", name)
        rows.append(scheduled)
        captures.append(capture(scheduled, (source,)))

    (tmp_path / "trials").mkdir()
    trial = trial_replay(Store(tmp_path / "trials"), origin="fixture")
    native = trial.evidence.record(pairs.EVIDENCE)["finishes"][0]["source"]
    trial_source = qual.Source(native["digest"], native["line"])
    stop_source = safety_and_custody_sources(tmp_path / "safety")
    for name, question, source in (("trials", "Q-TORO-3", trial_source),
                                   ("supervision", "Q-MAIN-10", stop_source),
                                   ("custody", "Q-REA-5", stop_source)):
        scheduled = slot(f"fixture-{name}", question, name)
        rows.append(scheduled)
        captures.append(capture(scheduled, (source,)))
    scope = plan(rows)
    result = qual.qualify(scope, replay_rows=captures, terminals=map(terminal, rows),
                          window=window(scope), trials=[trial])

    registry = json.loads(qual.REGISTRY.read_text())
    assert [row.question.id for row in result.questions] == [item["id"] for item in registry["questions"]]
    assert {profile for row in result.questions for profile in row.question.profiles} == {
        row.profile for row in rows
    }
    assert result.mixed_status == "FIXTURE"
    assert {row.question.id for row in result.questions if row.status == "FIXTURE"} == {
        *lifecycle_by_question, "Q-MAIN-1", "Q-3D-1", "Q-TOOLS-1", "Q-REA-1", "Q-TOOLS-3",
        "Q-TOOLS-7", "Q-TORO-3", "Q-MAIN-10", "Q-REA-5",
    }
    for entry in result.questions:
        assert not entry.live_dispatch
        if entry.status in {qual.MISSING, "MISMATCH"}:
            assert entry.question.gap
            assert {reason.split(":", 1)[1] for reason in entry.reasons
                    if reason.startswith("profile_input_missing:")} == set(entry.question.profiles)
    for alias in registry["dropped"]:
        assert result.select(alias["id"]) is result.select(alias["merged_into"])
    assert [coverage.profile for coverage in result.select("Q-MAIN-4").coverage] == [
        "command_microvm", "graphical_microvm", "packaged_guest",
    ]
    assert result.select("Q-MAIN-7").live_blockers[-1] == qual.TORO_HOLD


def test_crossed_gui_command_cohort_stays_in_denominator_and_blocks():
    rows = [slot("gui", "Q-MAIN-4", "graphical_microvm", mixed=True),
            slot("cmd", "Q-MAIN-4", "command_microvm", mixed=True),
            slot("vm", "Q-MAIN-4", "packaged_guest")]
    scope = plan(rows)
    crossed = replace(capture(rows[0]), profile="command_microvm")
    result = qual.qualify(scope, replay_rows=[crossed, *map(capture, rows[1:])],
                          terminals=map(terminal, rows), window=window(scope), baseline=baseline(scope))
    entry = result.select("Q-MAIN-4")
    assert entry.status == "MISMATCH"
    assert "capture_profile_mismatch:gui:graphical_microvm:command_microvm" in entry.reasons
    assert result.unbound_sources == crossed.sources
    assert sum(group.scheduled for group in entry.coverage) == 3
    assert sum(group.captured for group in entry.coverage) == 2
    assert not entry.live_dispatch


def test_outcome_biased_loss_is_visible_above_pooled_coverage_floor():
    rows = [slot(f"scheduled-{i}", "Q-MAIN-1", "protected") for i in range(5)]
    scope = plan(rows)
    outcomes = [terminal(row, outcome="failed" if i in (2, 3) else "completed")
                for i, row in enumerate(rows)]
    captures = list(map(capture, rows[:2] + rows[4:]))
    entry = qual.qualify(scope, replay_rows=captures, terminals=outcomes).select("Q-MAIN-1")
    assert [(group.outcome, group.scheduled, group.selected, group.captured, group.loss)
            for group in entry.coverage] == [
        ("completed", 3, 3, 3, Fraction(0)), ("failed", 2, 2, 0, Fraction(1)),
    ]
    assert "biased_sample_loss:protected" in entry.live_blockers
    assert "sample_coverage_below_floor:protected" not in entry.reasons
    assert "selected_capture_missing:scheduled-2" in entry.reasons
    assert entry.status == "MISMATCH"


def test_prespecified_unsampled_attempt_does_not_count_as_loss():
    rows = [slot("selected", "Q-MAIN-1", "protected"),
            slot("skipped", "Q-MAIN-1", "protected", selected=False)]
    scope = plan(rows)
    entry = qual.qualify(scope, replay_rows=[capture(rows[0])], terminals=map(terminal, rows)).select("Q-MAIN-1")
    group, = entry.coverage
    assert (group.scheduled, group.selected, group.captured, group.loss) == (2, 1, 1, 0)
    assert entry.status == "FIXTURE"


@pytest.mark.parametrize("outcome, verified", [("failed", True), ("completed", False)])
def test_profile_requires_independent_completion_and_verified_producer(outcome, verified):
    row = slot("only", "Q-MAIN-1", "protected")
    result = qual.qualify(plan([row]), replay_rows=[capture(row, verified=verified)],
                          terminals=[terminal(row, outcome=outcome)]).select("Q-MAIN-1")
    assert result.coverage[0].captured == 1
    assert result.status == "MISMATCH"
    assert "profile_input_missing:protected" in result.live_blockers


def test_sampled_grade_and_rare_unsampled_outcome_follow_pre_acquisition_schedule():
    selected = slot("selected", "Q-MAIN-1", "protected")
    skipped = slot("skipped", "Q-MAIN-1", "protected", selected=False)
    rows = [capture(selected, grade="sampled")]
    terminals = [terminal(selected), terminal(skipped, outcome="failed")]
    scope = plan([selected, skipped], capture_profile="sampled")
    assert qual.qualify(scope, replay_rows=rows, terminals=terminals).select("Q-MAIN-1").status == "FIXTURE"
    unsampled_stratum = replace(skipped, stratum="cold")
    result = qual.qualify(replace(scope, slots=(selected, unsampled_stratum)),
                          replay_rows=rows, terminals=terminals).select("Q-MAIN-1")
    assert "sample_selection_unobserved:protected" in result.reasons
    result = qual.qualify(replace(scope, capture_profile="boundary"),
                          replay_rows=rows, terminals=terminals).select("Q-MAIN-1")
    assert "selected_capture_sampled:selected" in result.reasons
    assert result.status == "MISMATCH"


@pytest.mark.parametrize("failure", ["no_overlap", "undrained", "wrong_timer", "mixed_clock", "missing_terminal"])
def test_mixed_window_requires_independent_concurrent_work_and_drain(failure):
    rows = [slot("render", "Q-3D-1", "render", mixed=True),
            slot("pool", "Q-TOOLS-1", "pool", mixed=True)]
    scope = plan(rows)
    mixed = window(scope)
    terminals = [terminal(row) for row in rows]
    if failure == "no_overlap":
        terminals[1] = terminal(rows[1], start=200, finish=240)
    elif failure == "undrained":
        mixed = replace(mixed, drained_ns=None)
    elif failure == "wrong_timer":
        mixed = replace(mixed, witness=rows[0].producer)
    elif failure == "mixed_clock":
        terminals[1] = replace(terminals[1], clock="other-boot")
    else:
        terminals.pop()
    result = qual.qualify(scope, replay_rows=map(capture, rows), terminals=terminals, window=mixed)
    assert result.mixed_status == "MISMATCH"
    assert result.mixed_issues
    assert not result.select("Q-3D-1").live_dispatch


def trial_replay(store, *, origin, binding=None, latency=100, path="observation", workload=WORK,
                 oracle=ORACLE, witness=WITNESS, profile="boundary", cpu=50, full_extra_ns=0,
                 extra_offers=0, unsampled=0):
    def sealed_trial(mode):
        name = f"{path}-{mode}"
        design = test_pairs.design(
            path=path, mode=mode, candidate_profile="off" if mode == "aa" else profile,
            workload_sha256=workload, oracle_sha256=oracle, witness_id=witness,
            owner_binding_sha256=binding,
        )
        registration, assignments, rows = test_pairs.inputs(
            design, sessions=name, latency=lambda _block, arm, _slot: (
                latency if mode != "aa" and arm == "B" else 100
            ), full_extra_ns=full_extra_ns if mode != "aa" else 0,
        )
        rows["arrivals"] = [replace(row, witness_id=witness) for row in rows["arrivals"]]
        rows["finishes"] = [replace(row, witness_id=witness, oracle_sha256=oracle)
                            for row in rows["finishes"]]
        rows["windows"] = [replace(row, witness_id=witness, collector_cpu_ns=cpu if row.arm == "B" else None)
                            for row in rows["windows"]]
        rows["drains"] = [replace(row, producer_id=witness) if row.producer_id == "outer" else row
                          for row in rows["drains"]]
        rows["drains"] = [
            replace(row, offered=row.offered + extra_offers, unsampled=unsampled,
                    sampled=row.sampled + extra_offers - unsampled,
                    emitted=row.emitted + extra_offers - unsampled,
                    drained=row.drained + extra_offers - unsampled)
            if mode != "aa" and row.arm == "B" and row.profile in pairs.ACTIVE_PROFILES else row
            for row in rows["drains"]
        ]
        for producer in (witness, "capture"):
            selected = [(kind, i, row) for kind, group in rows.items() for i, row in enumerate(group)
                        if getattr(row, "producer_id", getattr(row, "witness_id", None)) == producer]
            if not selected:
                continue
            cut_id = store.cut(f"{name}-{producer}", producer, pairs.NATIVE_EVIDENCE, TRIAL_FIELDS,
                               ("native_key",), [pairs.native_row(row) for _, _, row in selected])
            entries = store.archive.read_cut(cut_id)["rows"]
            for (kind, i, row), entry in zip(selected, entries, strict=True):
                coord = entry["coordinate"]
                rows[kind][i] = replace(row, source=pairs.Source(cut_id, coord["digest"], coord["line"]))
        evidence = pairs.seal_evidence(assignments, **rows, origin=origin)
        return registration, assignments, evidence

    on, aa = sealed_trial("decision"), sealed_trial("aa")
    archive = store.archive
    summary = pairs.summarize(*on, aa_trial=aa, archive=archive,
                              verified_owner_binding_sha256=binding)
    return qual.TrialReplay(summary, *on, archive, aa)


def test_stage_report_and_overhead_keep_fixture_out_of_live_evidence(tmp_path):
    store = Store(tmp_path)
    trial = trial_replay(store, origin="fixture")
    scope = plan()
    result = qual.qualify(scope, baseline=baseline(scope), trials=[trial])
    record, = result.overhead
    assert record.status == qual.MISSING
    assert record.metrics is None
    assert "matched_live_overhead_missing" in record.issues
    assert not result.select("Q-TORO-3").live_dispatch
    value = store.decisions.publish("Q-MAIN-9", **SCOPE)
    store.archive.reindex()
    assert store.decisions.replay(value["value_id"]) == value
    assert value["result"]["disposition"] == "OPTIMISE"


@pytest.mark.parametrize("latency, expected", [(100, "UNDER_TARGET"), (110, "EXCEEDS_TARGET")])
def test_replayed_measured_overhead_is_distinct_from_admission_and_signed_withdrawal(tmp_path, latency, expected):
    # Synthetic custody replay exercises the live *input contract* only.
    scope = plan()
    trial = trial_replay(Store(tmp_path), origin="live", binding=BINDING, latency=latency)
    bound = qual.qualify(scope, baseline=baseline(scope), trials=[trial])
    measured, = bound.overhead
    assert (measured.status, measured.budget_resolution) == ("MEASURED", expected)
    assert bool(measured.metrics)
    assert not bound.select("Q-MAIN-1").live_dispatch
    withdrawn = qual.qualify(scope, trials=[trial])
    unverified, = withdrawn.overhead
    assert unverified.status == qual.MISSING
    assert unverified.trial_sha256 == measured.trial_sha256
    assert "signed_baseline_missing_or_mismatched" in withdrawn.select("Q-MAIN-1").live_blockers


def sealed_coordinate(store, name, producer):
    cut_id = store.cut(name, producer, "fixture.boundary.v1", {"id": str}, ("id",), [{"id": name}])
    coord = store.archive.read_cut(cut_id)["rows"][0]["coordinate"]
    return qual.Source(coord["digest"], coord["line"], cut_id)


@pytest.fixture
def live_inputs(tmp_path):
    observed = [slot("protected", "Q-MAIN-1", "protected", mixed=True),
                slot("render", "Q-3D-1", "render", mixed=True)]
    future = [slot(attempt, "Q-MAIN-1", "protected", prospective=True)
              for attempt in ("new-attempt", "after-stop")]
    scope = plan(observed + future, path_bindings=(
        qual.PathBinding("observation", WORK, ORACLE, WITNESS),
        qual.PathBinding(qual.MIXED, "7" * 64, "8" * 64, "mixed-timer"),
    ))
    store = Store(tmp_path)
    trials = tuple(trial_replay(
        store, origin="live", binding=BINDING, path=path.path, workload=path.workload_sha256,
        oracle=path.oracle_sha256, witness=path.witness,
    ) for path in scope.path_bindings)
    captures = [capture(row, (sealed_coordinate(store, f"capture-{row.attempt_id}", row.producer),),
                        origin="live") for row in observed]
    terminals = [replace(terminal(row, origin="live"),
                         source=sealed_coordinate(store, f"outer-{row.attempt_id}", WITNESS)) for row in observed]
    mixed = replace(window(scope, origin="live"), source=sealed_coordinate(store, "mixed-window", WITNESS))
    return scope, dict(replay_rows=captures, terminals=terminals, window=mixed, trials=trials,
                       archive=store.archive), store


def test_dispatch_rechecks_current_baseline_and_defers_to_real_supervisor(tmp_path, live_inputs):
    scope, inputs, _ = live_inputs
    signed = baseline(scope)
    admitted = qual.qualify(scope, baseline=signed, **inputs)
    assert admitted.select("Q-MAIN-1").live_dispatch
    assert not qual.qualify(scope, **inputs).select("Q-MAIN-1").live_dispatch
    starts = []
    authority_guard = Lock()

    with Witness(tmp_path / "runtime.sqlite3", owner=OWNER, observer=WITNESS, clock_domain="timer-boot",
                 clock_ns=lambda: 100, max_capacity_age_ns=5) as supervisor:
        supervisor.grant_clearance(OWNER, custody_intact=True)
        supervisor.observe_capacity(OWNER, available_bytes=RAM_FLOOR_BYTES + 2048, observed_ns=100)
        for slot in admitted.pending:
            supervisor.reserve(OWNER, slot.attempt_id, process_identity=f"process-{slot.attempt_id}",
                               generation=1, reserved_bytes=1024)

        def dispatch(attempt, verifier, profile="protected"):
            qual.dispatch_live(admitted, "Q-MAIN-1", profile, attempt, lambda: starts.append(attempt),
                               verify_baseline=verifier, supervisor_dispatch=supervisor.dispatch,
                               authority_guard=authority_guard)

        authority = [signed]
        attempted = Event()

        def dispatch_while_withdrawing():
            attempted.set()
            dispatch("new-attempt", lambda _: authority[0])

        with ThreadPoolExecutor(max_workers=1) as worker:
            with authority_guard:
                pending = worker.submit(dispatch_while_withdrawing)
                assert attempted.wait(timeout=5)
                authority[0] = None
            with pytest.raises(PermissionError, match="current signed baseline"):
                pending.result(timeout=5)
        assert not any(row["kind"] in {"dispatch_intent", "stop"} for row in supervisor.journal())
        for attempt, profile in (("unplanned", "protected"), ("protected", "protected"),
                                 ("new-attempt", "render")):
            with pytest.raises(PermissionError):
                dispatch(attempt, lambda _: signed, profile)
        dispatch("new-attempt", lambda _: signed)
        with pytest.raises(EvidenceRejected, match="already left"):
            dispatch("new-attempt", lambda _: signed)

        def verify_during_stop(_):
            supervisor.stop(OWNER, reason="PARADA", trigger_ns=100)
            return signed

        with pytest.raises(AdmissionClosed, match="PARADA"):
            dispatch("after-stop", verify_during_stop)
        assert starts == ["new-attempt"]
        assert [row["attempt_id"] for row in supervisor.journal() if row["kind"] == "dispatch_intent"] == [
            "new-attempt",
        ]


def test_fixture_terminal_prevents_live_status_even_when_unsampled(live_inputs):
    scope, inputs, store = live_inputs
    row = slot("rare", "Q-MAIN-1", "protected", selected=False)
    scope = replace(scope, slots=(*scope.slots, row))
    rare = replace(terminal(row, origin="fixture", outcome="missed"),
                   source=sealed_coordinate(store, "outer-rare", WITNESS))
    result = qual.qualify(scope, replay_rows=inputs["replay_rows"],
                          terminals=[*inputs["terminals"], rare], archive=inputs["archive"])
    assert result.select("Q-MAIN-1").status == "FIXTURE"
    assert "independent_terminal_not_live" in result.select("Q-MAIN-1").live_blockers

    duplicate = replace(rare, source=inputs["terminals"][0].source)
    result = qual.qualify(scope, replay_rows=inputs["replay_rows"],
                          terminals=[*inputs["terminals"], duplicate], archive=inputs["archive"])
    assert "independent_terminal_coordinate_reused" in result.issues


@pytest.mark.parametrize("fault", ["unselected", "lost", "unverified", "foreign_origin"])
def test_mixed_load_requires_overlapping_verified_producer_capture(live_inputs, fault):
    scope, inputs, _ = live_inputs
    render = scope.slots[1]
    protected_capture, render_capture = inputs["replay_rows"]
    if fault == "unselected":
        scope = replace(scope, slots=(scope.slots[0], replace(render, selected=False), *scope.slots[2:]))
        captures = [protected_capture]
    else:
        changes = {"lost": {"capture": "lost"}, "unverified": {"verified": False},
                   "foreign_origin": {"origin": "fixture"}}[fault]
        captures = [protected_capture, replace(render_capture, **changes)]
    inputs = dict(inputs, replay_rows=captures, window=replace(inputs["window"], plan_sha256=scope.digest))
    result = qual.qualify(scope, baseline=baseline(scope), **inputs)
    assert "mixed_profiles_did_not_overlap" in result.mixed_issues
    assert not result.select("Q-MAIN-1").live_dispatch
    if fault == "foreign_origin":
        assert result.select("Q-3D-1").coverage[0].captured == 0


@pytest.mark.parametrize("fault", ["expired", "partial", "foreign_digest", "missing_cut", "wrong_producer"])
def test_archive_rejects_unverified_coordinates(tmp_path, fault):
    store = Store(tmp_path)
    row = slot("only", "Q-MAIN-1", "protected")
    parent = sealed_coordinate(store, "capture-only", row.producer)
    outer = sealed_coordinate(store, "terminal-only", WITNESS)
    captured = capture(row, (parent,), origin="live")
    witnessed = replace(terminal(row, origin="live"), source=outer)
    scope = plan([row])
    args = {"archive": store.archive, "terminals": [witnessed]}
    accepted = qual.qualify(scope, replay_rows=[captured], **args).select("Q-MAIN-1")
    assert (accepted.status, accepted.sources[0].cut_id is not None) == ("LIVE", True)
    if fault == "expired":
        store.archive.record_expiry(parent.digest)
    elif fault == "partial":
        path = tmp_path / "partial.jsonl"
        path.write_bytes(b'{"id":"partial"}\n{"id":')
        store.policies["partial"] = ExportPolicy(path, row.producer, "fixture.boundary.v1",
                                                {"id": str}, ("id",))
        cut = store.archive.publish_cut("partial", "export")
        parent = qual.Source(cut["manifest"]["object_digest"], 1, cut["cut_id"])
    elif fault == "foreign_digest":
        parent = replace(parent, digest="9" * 64)
    elif fault == "missing_cut":
        parent = replace(parent, cut_id=None)
    else:
        parent = outer
    result = qual.qualify(scope, replay_rows=[replace(captured, sources=(parent,))], **args)
    assert "capture_source_unverified:only" in result.issues
    assert parent in result.unbound_sources
    assert result.select("Q-MAIN-1").coverage[0].captured == 0


def test_toro_requires_owner_scope_only_for_the_physical_trial(tmp_path):
    store = Store(tmp_path)
    ordinary = slot("ordinary", "Q-3D-3", "movement")
    toro = replace(ordinary, toro=True)
    auth = qual.VerifiedToroAuthorization("Q-3D-3", OWNER, "movement", WORK,
                                          sealed_coordinate(store, "toro-authorization", OWNER))
    assert qual.TORO_HOLD not in qual.qualify(plan([ordinary])).select("Q-3D-3").live_blockers
    assert qual.TORO_HOLD in qual.qualify(plan([toro])).select("Q-3D-3").live_blockers
    for authorization in (auth, replace(auth, owner="different"), replace(auth, workload_sha256=HOST),
                          replace(auth, profile="render"), replace(auth, source=replace(auth.source, cut_id=None))):
        result = qual.qualify(plan([toro]), archive=store.archive, toro_authorizations=[authorization])
        assert (qual.TORO_HOLD not in result.select("Q-3D-3").live_blockers) == (authorization == auth)
    questions, _ = qual.load_registry()
    assert questions["Q-3D-3"].needs_toro and questions["Q-3D-3"].needs_cross_front == ("TORO",)
    assert questions["Q-MAIN-10"].safety_invariant
    assert "render" in questions["Q-TORO-2"].profiles


def test_registry_cache_tracks_changed_content_and_does_not_share_mutable_mappings(tmp_path):
    path = tmp_path / "registry.json"
    payload = json.loads(qual.REGISTRY.read_bytes())
    path.write_text(json.dumps(payload))
    before = qual._decode_registry.cache_info().hits
    qual.load_registry(path)[0].clear()
    assert qual.load_registry(path)[0]["Q-MAIN-1"].gap == payload["questions"][0]["gap"]
    assert qual._decode_registry.cache_info().hits > before
    payload["questions"][0]["gap"] = "new_gap"
    path.write_text(json.dumps(payload))
    assert qual.load_registry(path)[0]["Q-MAIN-1"].gap == "new_gap"


def test_replay_cache_reuses_verified_seals_and_rechecks_owner_and_witness(live_inputs, monkeypatch):
    scope, inputs, _ = live_inputs
    observation_trial, mixed_trial = inputs["trials"]
    replay = pairs.replay
    calls = []

    def count(*args, **kwargs):
        calls.append(kwargs["verified_owner_binding_sha256"])
        return replay(*args, **kwargs)

    monkeypatch.setattr(pairs, "replay", count)
    duplicate = replace(observation_trial)
    result = qual.qualify(scope, baseline=baseline(scope),
                          **dict(inputs, trials=(observation_trial, duplicate, mixed_trial)))
    assert all(not row.issues for row in result.overhead)
    assert calls == [BINDING, BINDING]
    wrong_witness = replace(scope.path_bindings[0], witness="other-witness")
    wrong = replace(scope, path_bindings=(wrong_witness, scope.path_bindings[1]))
    result = qual.qualify(wrong, baseline=baseline(wrong), **inputs)
    observed = next(row for row in result.overhead if row.path == "observation")
    assert "overhead_scope_mismatch" in observed.issues
    withdrawn = qual.qualify(scope, **inputs)
    assert calls[-2:] == [None, None]
    assert all(row.status == qual.MISSING for row in withdrawn.overhead)


@pytest.mark.parametrize("changes, reason", [
    ({"cpu": None}, "main_scope_cost_missing"),
    ({"cpu": 90}, "main_scope_budget_exceeded"),
    ({"cpu": 110}, "main_interval_share_unqualified"),
    ({"full_extra_ns": 275}, "main_goodput_budget_unqualified:full_goodput_loss_pct"),
    ({"extra_offers": 1}, "main_scope_denominator_unverified"),
])
def test_main_owner_budget_applies_below_engine_budget(tmp_path, changes, reason):
    scope = plan()
    trial = trial_replay(Store(tmp_path), origin="live", binding=BINDING, **changes)
    result = qual.qualify(scope, baseline=baseline(scope), trials=[trial])
    record, = result.overhead
    assert record.budget_resolution == "UNDER_TARGET"
    assert reason in record.issues
    for question in ("Q-MAIN-1", "Q-TORO-3", "Q-MAIN-9"):
        assert "matched_overhead_unqualified:observation" in result.select(question).live_blockers


def test_main_scope_denominator_includes_unsampled_offers(tmp_path):
    scope = plan([slot("protected", "Q-MAIN-1", "protected")], capture_profile="sampled")
    trial = trial_replay(Store(tmp_path), origin="live", binding=BINDING, profile="sampled",
                         cpu=82, unsampled=1)
    record, = qual.qualify(scope, baseline=baseline(scope), trials=[trial]).overhead
    assert record.budget_resolution == "UNDER_TARGET"
    assert not record.issues


def _c1_fixture_campaign(root, *, omitted=(), clean_rewind_plant=False):
    from engine.custody.archive import Archive, _json
    from engine.custody.cas import EvidenceCAS
    from engine.safety import test_venue

    cas = EvidenceCAS(root / "cas")
    archive_root = root / "boundaries"
    controls, run_dirs = {}, {}
    manifest = None

    def add(identity, cell, source, role, *, issues=(), metrics=None):
        nonlocal manifest
        if identity in omitted:
            return
        spec, raw = source
        registration = cas.put(_json({"cell": cell, "registration": spec}))
        observations = cas.put(_json({"cell": cell, "observations": raw}))
        manifest = cas.bind(identity, (registration, observations), {"cell": cell, "origin": "fixture"})
        controls[identity] = {"cell": cell, "role": role, "issues": issues, "metrics": metrics or {}}

    readiness, queue, retirement, journal, reconnect, rewind = qual.C1_CELLS
    for identity, fault, issues in (
        ("ready-healthy", None, ()),
        ("ready-missing-terminal", "missing-terminal", (("offer-1", "finished:missing_boundary"),)),
        ("ready-reversed-receipt", "reversed-receipt", (("offer-1", "unverified_receipt_order"),)),
    ):
        _, assignment, cuts, run, kwargs = lifecycle_fixtures.c1_readiness_inputs(
            root / identity, fault, archive_root=archive_root, run_id=identity,
        )
        run_dirs[identity] = run
        offer, sink = kwargs["offer"], kwargs["sink"]
        registration = {"assignment": asdict(assignment), "producer_version": sink["build"], "sink": sink,
                        "retirement": kwargs["retirement_spec"],
                        "offer": {key: offer[key] for key in ("clock", "occurrence", "scheduled_ns")}}
        raw = {"cut_ids": cuts, "timing": {key: value for key, value in offer.items() if key != "scheduled_ns"},
               "retirement": kwargs["retirement_evidence"]}
        role = {None: "healthy", "missing-terminal": "plant", "reversed-receipt": "negative"}[fault]
        terminal_missing = fault == "missing-terminal"
        add(identity, readiness, (registration, raw), role, issues=issues,
            metrics={"retained_charge_bytes": 4096 if terminal_missing else 0, "settled": not terminal_missing})

    add("queue-healthy", queue, test_venue.c1_queue_inputs(size=8), "healthy", metrics={"refusals": ()})
    add("queue-overflow", queue, test_venue.c1_queue_inputs(), "plant",
        metrics={"offered": 9, "admitted": 8, "refusals": ("offer-9",)})
    add("queue-forgotten-refusal", queue, test_venue.c1_queue_inputs("dropped-refusal"), "negative",
        issues=(("offer-9", "missing_queue_disposition"),))

    add("retirement-healthy", retirement, test_venue.c1_retirement_inputs(), "healthy",
        metrics={"settled": True})
    add("retirement-late", retirement, test_venue.c1_retirement_inputs("reservation"), "negative",
        issues=(("reservation-a", "late_reservation_release"),), metrics={"settled": False})
    add("retirement-r-plant", retirement, test_venue.c1_census_inputs("plant"), "plant",
        metrics={"pss_slope": 1_048_576, "measured_cycles": 20})
    add("retirement-r-sham", retirement, test_venue.c1_census_inputs("sham"), "healthy",
        metrics={"pss_slope": 0, "measured_cycles": 20})

    add("journal-healthy", journal, lifecycle_fixtures.c1_journal_inputs(), "healthy",
        metrics={"strict": True, "reopened": ("write-a", "write-b")})
    add("journal-omitted", journal, lifecycle_fixtures.c1_journal_inputs("omitted"), "negative",
        issues=(("write-b", "omitted_acknowledged_row"), ("journal-a", "writer_independent_anchor_mismatch"),
                ("journal-a", "acknowledgement_order_mismatch"), ("checkpoint-a", "checkpoint_membership_mismatch")),
        metrics={"recovered": False, "reopened": ("write-a",)})
    add("journal-torn", journal, lifecycle_fixtures.c1_journal_inputs("torn"), "plant",
        issues=(("journal-a:2", "torn_commit"),), metrics={"recovered": True, "strict": False})

    for identity, fault, issues in (
        ("reconnect-healthy", None, ()),
        ("reconnect-accepted-stale", "nonce", (("reconnect-0", "reused_nonce"),)),
        ("reconnect-accounted-refusal", "refusal", ()),
    ):
        spec, evidence = lifecycle_fixtures.c1_reconnect_inputs(fault=fault)
        spec["tail"] = {"block": identity, "arm": "a", "lease": f"lease-{identity}",
                        "server_generation": "fixture-server-boot:42:7", "producer": "client-oracle",
                        "start_ns": 10, "end_ns": 30_000_000_010,
                        "windows": [{"id": "burst-start", "occurrences": ["reconnect-0", "reconnect-1"]}]}
        raw = {"peers_jsonl_hex": b"".join(_json(row) + b"\n" for row in evidence["peers"]).hex()}
        metrics = {"tail_frequency": Fraction(1, 16)} if fault == "refusal" else None
        role = {None: "healthy", "refusal": "plant", "nonce": "negative"}[fault]
        add(identity, reconnect, (spec, raw), role, issues=issues, metrics=metrics)

    add("rewind-healthy", rewind, lifecycle_fixtures.c1_rewind_inputs(), "healthy",
        metrics={"disposition": "verified", "checkpoint_to_effect_ns": 60})
    if clean_rewind_plant:
        add("rewind-stale", rewind, lifecycle_fixtures.c1_rewind_inputs(), "plant",
            metrics={"disposition": "verified"})
    else:
        add("rewind-stale", rewind, lifecycle_fixtures.c1_rewind_inputs("stale"), "plant",
            issues=(("rewind-command", "stale_generation_command"),), metrics={"disposition": "outcome_unknown"})
    add("rewind-after-stop", rewind, lifecycle_fixtures.c1_rewind_inputs("after-stop"), "negative",
        issues=(("rewind-command", "effect_after_stop"),))
    reader = Archive(archive_root, {}, max_cut_bytes=1 << 16, disk_reserve_bytes=1)
    return cas, manifest, controls, reader, run_dirs


def test_c1_fixture_qualification_independently_reopens_six_cells(tmp_path):
    cas, manifest, controls, reader, run_dirs = _c1_fixture_campaign(tmp_path)
    report = qual.qualify_c1(cas, manifest, controls, archive=reader, run_dirs=run_dirs)
    assert len(report["cells"]) == 6 and all(cell["status"] == "QUALIFIED_FIXTURE"
                                            for cell in report["cells"].values())
    assert len(report["results"]) == 19
    assert report["physical_support"] is None and report["physical_floor"] == qual.MISSING
    assert report["results"]["ready-missing-terminal"]["assigned_latency"]["p95"]["value_ns"] is None
    good = report["results"]["reconnect-healthy"]
    assert good["tail"].status == "COMPLETE" and good["tail"].frequency == 0
    assert good["tail"].assigned == 16 and good["assigned_latency"]["p95"]["value_ns"] == 20
    refusal = report["results"]["reconnect-accounted-refusal"]
    assert refusal["tail"].frequency == Fraction(1, 16) and refusal["tail"].longest_run == 1
    assert refusal["tail"].concentration == Fraction(1, 2)
    assert refusal["tail"].runs[0].coordinates[0].line == 1
    assert refusal["assigned_latency"]["p95"]["value_ns"] is None
    assert report["results"]["reconnect-accepted-stale"]["tail"].status == "INCOMPLETE"

    controls["rewind-stale"]["issues"] = ()
    changed = qual.qualify_c1(cas, manifest, controls, archive=reader, run_dirs=run_dirs)
    assert changed["cells"][qual.C1_CELLS[-1]] == {
        "status": "HOLD", "controls": ("rewind-after-stop", "rewind-healthy", "rewind-stale"), "mismatches": ("rewind-stale",),
    }


@pytest.mark.parametrize("defect", ["swapped_operands", "mislabelled_live"])
def test_c1_refuses_unbound_cas_operands(tmp_path, defect):
    from engine.custody.archive import _json
    from engine.custody.cas import CASError, EvidenceCAS

    cas = EvidenceCAS(tmp_path / "objects")
    cell = qual.C1_CELLS[3]
    spec, raw = lifecycle_fixtures.c1_journal_inputs()
    operands = [cas.put(_json(row)) for row in (
        {"cell": cell, "registration": spec}, {"cell": cell, "observations": raw},
    )]
    if defect == "swapped_operands":
        operands.reverse()
    origin = "live" if defect == "mislabelled_live" else "fixture"
    manifest = cas.bind("journal-test", operands, {"cell": cell, "origin": origin})
    with pytest.raises(CASError, match="reducer_failed") as failure:
        qual.reopen_c1_cells(cas, manifest)
    cause = failure.value.__cause__
    assert isinstance(cause, ValueError)
    assert str(cause) == ("c1_operand_order_or_cell_mismatch" if defect == "swapped_operands"
                          else "invalid_offline_c1_binding")


@pytest.mark.parametrize("mutant", ["readiness", "queue", "retirement", "journal", "reconnect", "rewind", "r"])
def test_c1_fault_oracle_kills_weakened_rule(mutant, tmp_path):
    import inspect

    from engine.safety import test_venue, venue
    from engine.upstream.adapters import SourceBinding

    if mutant == "readiness":
        ready_arguments = lifecycle_fixtures.c1_readiness_inputs(tmp_path, "stale-surface")

    def ready(_):
        archive, assignment, cuts, run, kwargs = ready_arguments
        changed = lifecycle.replay_c1_readiness(archive, assignment, cuts, run_dir=run,
                                                binding=SourceBinding(kwargs["sink"]["build"]), **kwargs)
        assert ("offer-1", "fresh_frame:readiness_marker_mismatch") in changed["issues"]

    def guard(function, arguments, finding):
        assert finding in function(*arguments)["issues"]

    def slope(function):
        assert function(*test_venue.c1_census_inputs("plant"))["pss_slope"] == 1_048_576

    candidates = {
        "readiness": (lifecycle._boundary_issue, "if row.marker != assignment.readiness_marker:",
                      "if False:", ready),
        "queue": (venue.replay_c1_queue, 'issues.append((occurrence, "missing_queue_disposition"))', "pass",
                  lambda f: guard(f, test_venue.c1_queue_inputs("dropped-refusal"),
                                  ("offer-9", "missing_queue_disposition"))),
        "retirement": (venue.replay_c1_retirement, "elif closed > deadline:", "elif False:",
                       lambda f: guard(f, test_venue.c1_retirement_inputs("reservation"),
                                       ("reservation-a", "late_reservation_release"))),
        "journal": (lifecycle.replay_c1_journal, 'recovery.append((occurrence, "omitted_acknowledged_row"))', "pass",
                    lambda f: guard(f, lifecycle_fixtures.c1_journal_inputs("omitted"),
                                    ("write-b", "omitted_acknowledged_row"))),
        "reconnect": (lifecycle.replay_c1_reconnect, "nonce in old_nonces else", "False else",
                      lambda f: guard(f, lifecycle_fixtures.c1_reconnect_inputs(fault="nonce"),
                                      ("reconnect-0", "reused_nonce"))),
        "rewind": (lifecycle.replay_c1_rewind, 'issues.append((command["occurrence"], "stale_generation_command"))',
                   "pass", lambda f: guard(f, lifecycle_fixtures.c1_rewind_inputs("stale"),
                                           ("rewind-command", "stale_generation_command"))),
        "r": (venue.replay_c1_census, "_c1_ols(settled)", "_c1_ols(rss_anon) * 0", slope),
    }
    function, before, after, oracle = candidates[mutant]
    source = inspect.getsource(function)
    assert source.count(before) == 1
    environment = function.__globals__.copy()
    exec(compile(source.replace(before, after), "<c1 mutant>", "exec"), environment)
    changed = environment[function.__name__]
    if mutant == "readiness":
        from unittest.mock import patch

        oracle(function)
        with patch.object(lifecycle, function.__name__, changed), pytest.raises(AssertionError):
            oracle(changed)
    else:
        oracle(function)
        with pytest.raises(AssertionError):
            oracle(changed)


def test_c1_timing_guard_checks_observer_and_each_protected_stage():
    fixtures = observation_fixtures
    healthy = fixtures.scheduled_replay(11), fixtures.scheduled_replay(12)
    settings = {"light": "light", "detailed": "detailed", "stage_limits_ns": fixtures.STAGE_LIMITS}
    assert qual.qualify_c1_timing(fixtures.observer_pairs(0), healthy, **settings).status == "PASS"
    observation_fault = qual.qualify_c1_timing(fixtures.observer_pairs(10), healthy, **settings)
    assert observation_fault.status == "VOID"
    assert ("fixture-slot", "observer_interference:offered_response") in observation_fault.issues
    pair = healthy[0], fixtures.scheduled_replay(12, shift_capture=-10)
    cancellation = qual.qualify_c1_timing(fixtures.observer_pairs(0), pair, **settings)
    assert cancellation.status == "VETO"
    assert cancellation.issues == (("fixture-slot", "protected_stage_harm:captured_to_decoded"),)

    light, detailed, mixed = fixtures.observer_pairs(0)
    missing = qual.qualify_c1_timing((light, detailed, (mixed[0], mixed[0])), healthy, **settings)
    assert missing.status == "INCOMPLETE"


@pytest.mark.parametrize("missing", [False, True, "capture-only"])
def test_c1_registered_collector_requires_its_independent_cut(tmp_path, missing, monkeypatch):
    from engine.custody.archive import Archive, _json
    from engine.custody.capture import CUT_SCHEMA, TERMINAL_SCHEMA, export_policy
    from engine.custody.cas import EvidenceCAS

    archive, assignment, cuts, root, inputs = lifecycle_fixtures.c1_readiness_inputs(tmp_path / "cuts")
    offer, sink = inputs["offer"], inputs["sink"]
    registration = {"assignment": asdict(assignment), "producer_version": sink["build"], "sink": sink,
                    "retirement": inputs["retirement_spec"],
                    "offer": {key: offer[key] for key in ("clock", "occurrence", "scheduled_ns")},
                    "collector": {"producer": "capture-producer", "witness": "independent-witness",
                                  "binding": {"capture_source": "native-cut", "terminal_source": "arrival",
                                              "generation": "generation", "producer": 2, "clock_domain": 5,
                                              "first": 1, "last": 1, "attempts": {"offer-1": 1}}}}
    evidence = {"cut_ids": cuts, "timing": {key: value for key, value in offer.items() if key != "scheduled_ns"},
                "retirement": inputs["retirement_evidence"], "capture": {
                    "capture_cut": "a" * 64, "terminal_cut": "b" * 64,
                }}
    path = tmp_path / "capture.jsonl"
    terminal = tmp_path / "terminal.jsonl"
    archive = Archive(archive.root, {
        "native-cut": export_policy(path, "capture-producer", CUT_SCHEMA),
        "arrival": export_policy(terminal, "independent-witness", TERMINAL_SCHEMA),
    }, max_cut_bytes=1 << 16, disk_reserve_bytes=1)
    header = {"schema": CUT_SCHEMA, "kind": "header", "producer": 2, "row_key": "cut:2:1",
              "counts": {"offered": 1, "unsampled": 0, "sampled": 1, "emitted": 1, "dropped": 0, "drained": 1},
              "first": 1, "last": 1, "sealed_count": 0}
    record = {"schema": CUT_SCHEMA, "kind": "record", "producer": 2, "row_key": "cut:2:1:sequence:1",
              "ordinal": 1, "boundary": {"attempt": 1, "sequence": 1, "tick_ns": 40, "counter": 0,
                                        "clock_domain": 5, "stage": 1, "counter_valid": False}}
    path.write_bytes(_json(header) + b"\n" + _json(record) + b"\n")
    evidence["capture"]["capture_cut"] = archive.publish_cut("native-cut", "generation")["cut_id"]
    if not missing:
        terminal.write_bytes(_json({"schema": TERMINAL_SCHEMA, "producer": 2, "attempt": 1, "clock_domain": 5,
                                    "start_ns": 20, "finish_ns": 80, "disposition": "COMPLETED"}) + b"\n")
        evidence["capture"]["terminal_cut"] = archive.publish_cut("arrival", "generation", mandatory=True)["cut_id"]
    cas = EvidenceCAS(tmp_path / "cas")
    cell = qual.C1_CELLS[0]
    operands = [cas.put(_json(data)) for data in (
        {"cell": cell, "registration": registration}, {"cell": cell, "observations": evidence},
    )]
    manifest = cas.bind("registered-collector", operands, {"cell": cell, "origin": "fixture"})
    if missing == "capture-only":
        replay_readiness = lifecycle.replay_c1_readiness

        def without_collector(*args, collector_replays, **kwargs):
            result = replay_readiness(*args, **kwargs)
            assert result["issues"] == () and result["offer_to_effect_ns"] == 60
            return result

        monkeypatch.setattr(lifecycle, "replay_c1_readiness", without_collector)
    result = qual.reopen_c1_cells(cas, manifest, archive=archive, run_dirs={sink["run_id"]: root})
    output = result["registered-collector"]
    if missing:
        assert any(subject == "offer-1" for subject, _ in output["issues"])
        if missing is True:
            assert ("offer-1", "collector:INVALID_REPLAY") in output["issues"]
        assert output["offer_to_effect_ns"] is None and output["dispatch_to_effect_ns"] is None
    else:
        assert not output["issues"] and output["offer_to_effect_ns"] == 60
    assert output["settled"] and output["retained_charge_bytes"] == 0


def _c1_reopen_fixture(root, cell, spec, raw):
    from engine.custody.archive import _json
    from engine.custody.cas import EvidenceCAS

    cas = EvidenceCAS(root / "cas")
    registration = cas.put(_json({"cell": cell, "registration": spec}))
    observations = cas.put(_json({"cell": cell, "observations": raw}))
    manifest = cas.bind("fixture", (registration, observations), {"cell": cell, "origin": "fixture"})
    return qual.reopen_c1_cells(cas, manifest)["fixture"]


@pytest.mark.parametrize(("fault", "size", "end", "reason"), [
    ("old-fd", 16, 40, "old_connection_not_retired"),
    (None, 4, 15, "reconnect_terminal_outside_tail_window"),
    ("refusal", 4, 15, "reconnect_terminal_outside_tail_window"),
    (None, 4, 30, None),
])
def test_c1_reopen_reconnect_requires_retirement_and_in_window_terminal(tmp_path, fault, size, end, reason):
    from engine.custody.archive import _json

    spec, evidence = lifecycle_fixtures.c1_reconnect_inputs(size=size, fault=fault)
    spec["tail"] = {"block": "burst", "arm": "a", "lease": "lease",
                    "server_generation": "fixture-server", "producer": "client-oracle",
                    "start_ns": 10, "end_ns": end,
                    "windows": [{"id": "burst-start", "occurrences": ["reconnect-0", "reconnect-1"]}]}
    raw = {"peers_jsonl_hex": b"".join(_json(row) + b"\n" for row in evidence["peers"]).hex()}
    replay = _c1_reopen_fixture(tmp_path, qual.C1_CELLS[4], spec, raw)
    if reason is None:
        assert replay["issues"] == () and replay["tail"].status == "COMPLETE"
        assert replay["assigned_latency"]["p95"]["value_ns"] == 20
    else:
        subject = "old-socket-0" if fault == "old-fd" else "reconnect-0"
        assert (subject, reason) in replay["issues"]
        assert replay["tail"].status == "INCOMPLETE" and replay["dispositions"]["reconnect-0"] == "outcome_unknown"
        assert replay["latencies"] == ()
        assert all(rank["value_ns"] is None for rank in replay["assigned_latency"].values())


@pytest.mark.parametrize(("control", "fault", "reason", "pss", "shmem"), [
    ("plant", "sub-threshold", "retention_plant_below_sensitivity", 524_287, 0),
    ("sham", "pss-leak", "sham_retained_memory", 1_048_576, 0),
    ("sham", "shmem-leak", "sham_retained_memory", 0, 1_048_576),
])
def test_c1_census_control_requires_measured_sensitivity_and_clean_sham(tmp_path, control, fault, reason, pss, shmem):
    from engine.safety.test_venue import c1_census_inputs

    spec, raw = c1_census_inputs(control, fault)
    replay = _c1_reopen_fixture(tmp_path, qual.C1_CELLS[2], spec, raw)
    assert replay["issues"] == ((spec["block"], reason),)
    assert (replay["pss_slope"], replay["shmem_slope"]) == (pss, shmem)


@pytest.mark.parametrize("fault", [
    "absent-endpoints", "missing-retirement-fault", "clean-negative", "faulty-healthy", "non-discriminating-plant",
])
def test_c1_qualification_requires_both_endpoints_and_discriminating_controls(tmp_path, fault):
    omitted = {
        "absent-endpoints": ("retirement-healthy", "retirement-late"),
        "missing-retirement-fault": ("retirement-late",),
    }.get(fault, ())
    cas, manifest, controls, reader, runs = _c1_fixture_campaign(
        tmp_path, omitted=omitted, clean_rewind_plant=fault == "absent-endpoints",
    )
    if fault == "clean-negative":
        controls["reconnect-accounted-refusal"]["role"] = "negative"
    elif fault == "faulty-healthy":
        controls["journal-torn"]["role"] = "healthy"
    elif fault == "non-discriminating-plant":
        controls["reconnect-accounted-refusal"]["metrics"] = {"origin": "fixture"}
    cells = qual.qualify_c1(cas, manifest, controls, archive=reader, run_dirs=runs)["cells"]
    cell = {"clean-negative": 4, "faulty-healthy": 3, "non-discriminating-plant": 4}.get(fault, 2)
    assert cells[qual.C1_CELLS[cell]]["status"] == "HOLD"
    if fault == "absent-endpoints":
        assert cells[qual.C1_CELLS[5]]["status"] == "HOLD"


@pytest.mark.parametrize("mutant", [
    "sensitivity", "sham-pss", "shmem-output",
    "ready-terminal", "ready-receipt", "ready-horizon",
    "journal-ack", "journal-recovery", "journal-anchor",
    "reconnect-horizon", "reconnect-drain", "rewind-horizon", "rewind-drain", "rewind-stop",
    "queue-incumbent", "queue-horizon", "queue-overflow",
    "sink-build", "sink-row-build", "ready-schedule", "ready-clock", "journal-registration",
    "reconnect-refusal", "reconnect-sequence", "reconnect-socket",
    "pre-stop-owner", "settled-cadence", "queue-offer-order",
    "ready-drain-occurrence", "ready-drain-clock", "ready-drain-stop", "ready-drain-allocation",
    "ready-drain-charge", "ready-drain-span", "ready-drain-before-effect", "ready-drain-issue",
    "ack-order", "reconnect-unassigned", "sink-extra", "sink-symlink", "sink-component-extra",
    "queue-ram-cap", "queue-resume", "queue-enqueue-before-offer", "queue-unassigned",
    "queue-clock", "queue-receipt-before-dequeue", "queue-reserve-before-dequeue", "queue-post-after-receipt",
    "queue-late-refund", "census-unassigned", "census-missing", "census-clock",
])
def test_c1_fault_oracle_kills_review_predicate_mutants(mutant, tmp_path, monkeypatch):
    import inspect

    from engine.safety import test_venue, venue

    def census(*args):
        test_c1_census_control_requires_measured_sensitivity_and_clean_sham(tmp_path, *args)

    def ready(fault, reason):
        lifecycle_fixtures.test_c1_readiness_faults_withhold_credit_and_localize(tmp_path / fault, fault, reason)

    def ready_sink(fault, reason):
        lifecycle_fixtures.test_c1_readiness_rejects_resealed_nonconforming_sink(tmp_path / fault, fault, reason)

    def ready_drain(fault):
        lifecycle_fixtures.test_c1_readiness_binds_retirement_to_verified_effect(tmp_path / fault, fault)

    def sink_entries(fault):
        lifecycle_fixtures.test_c1_closed_sink_rejects_unmanifested_entries(tmp_path / fault, fault)

    journal = lifecycle_fixtures.test_c1_journal_recovery_binds_timing_membership_and_torn_tail
    reconnect = lifecycle_fixtures.test_c1_reconnect_rejects_stale_effect_and_leaking_authority
    rewind = lifecycle_fixtures.test_c1_rewind_preserves_unknown_and_names_affected_evidence
    queue = test_venue.test_c1_queue_faults_name_affected_occurrence_or_reservation
    queue_credit = test_venue.test_c1_queue_guards_withhold_affected_credit
    cycles = test_venue.test_c1_census_rejects_wrong_cycle_coverage
    candidates = {
        "sensitivity": (qual.reopen_c1_cells, "slope < venue.C1_SENSITIVITY_BYTES_PER_CYCLE", "False",
                        census, ("plant", "sub-threshold", "retention_plant_below_sensitivity", 524_287, 0)),
        "sham-pss": (qual.reopen_c1_cells, "slope != 0 or", "False or",
                     census, ("sham", "pss-leak", "sham_retained_memory", 1_048_576, 0)),
        "shmem-output": (venue.replay_c1_census, "_c1_ols(shmem) if not issues else None", "0",
                         census, ("sham", "shmem-leak", "sham_retained_memory", 0, 1_048_576)),
        "ready-terminal": (lifecycle.replay_c1_readiness, 'attempt.outcome not in (None, "completed")', "False",
                           ready, ("failed-terminal", "readiness_terminal_not_completed")),
        "ready-receipt": (lifecycle.replay_c1_readiness, 'issues.append((occurrence, "unverified_receipt_order"))',
                          "pass", ready, ("reversed-receipt", "unverified_receipt_order")),
        "ready-horizon": (lifecycle.replay_c1_readiness, "ready > C1_OPERATION_NS", "False",
                          ready, ("late-effect", "readiness_outside_horizon")),
        "journal-ack": (lifecycle.replay_c1_journal, 'not 0 <= ack["ack_ns"] - offered <= C1_OPERATION_NS',
                        "not 0 <= ack[\"ack_ns\"] - offered", journal,
                        ("late-ack", ("write-a", "invalid_acknowledgement_witness"))),
        "journal-recovery": (lifecycle.replay_c1_journal, "not 0 <= recovery_end - recovery_start <= C1_OPERATION_NS",
                             "not 0 <= recovery_end - recovery_start", journal,
                             ("late-recovery", ("journal-a", "unverified_recovery_timing"))),
        "journal-anchor": (lifecycle.replay_c1_journal, 'if seq != max(row["sequence"] for row in acknowledged.values()):',
                           "if False:", journal, ("early-anchor", ("journal-a", "anchor_acknowledgement_cut_mismatch"))),
        "reconnect-horizon": (lifecycle.replay_c1_reconnect, '0 <= row["verified_ns"] - offer["offered_ns"] <= C1_OPERATION_NS',
                              '0 <= row["verified_ns"] - offer["offered_ns"]', reconnect,
                              ("late-effect", "reconnect-0", "reconnect_effect_outside_horizon")),
        "reconnect-drain": (lifecycle.replay_c1_reconnect, ' <= C1_DRAIN_NS', "", reconnect,
                            ("late-drain", "old-socket-0", "old_connection_not_retired")),
        "rewind-horizon": (lifecycle.replay_c1_rewind, "stamps[-1] - stamps[0] > C1_OPERATION_NS", "False",
                           rewind, ("late-effect", "rewind-command", "unverified_rewind_order")),
        "rewind-drain": (lifecycle.replay_c1_rewind, " <= C1_DRAIN_NS", "", rewind,
                         ("late-drain", "capsule-a", "rewind_retirement_unverified")),
        "rewind-stop": (lifecycle.replay_c1_rewind, 'stamps[-1] > spec["stop_ns"]', "False",
                        rewind, ("after-stop", "rewind-command", "effect_after_stop")),
        "queue-incumbent": (venue.replay_c1_queue, 'issues.append((reservation, "incumbent_charge_changed"))',
                            "pass", queue, ("incumbent", "incumbent-lease", "incumbent_charge_changed")),
        "queue-horizon": (venue.replay_c1_queue, '0 <= receipt - offer["offered_ns"] <= C1_OPERATION_NS',
                          '0 <= receipt - offer["offered_ns"]', queue,
                          ("late-receipt", "offer-1", "queue_disposition_outside_horizon")),
        "queue-overflow": (venue.replay_c1_queue, "receipt >= resume", "False",
                           queue, ("late-overflow", "offer-9", "late_overflow_refusal")),
        "sink-build": (lifecycle.read_c1_receipt, 'registration["build"] != binding.producer_version', "False",
                       ready_sink, ("registration-build", "sink_build_binding_mismatch")),
        "sink-row-build": (lifecycle.read_c1_receipt, 'row["build"] != binding.producer_version', "False",
                           ready_sink, ("row-build", "sink_source_binding_mismatch")),
        "ready-schedule": (lifecycle.replay_c1_readiness, 'issues.append((occurrence, "schedule_boundary_mismatch"))',
                           "pass", ready, ("foreign-schedule", "schedule_boundary_mismatch")),
        "ready-clock": (lifecycle.replay_c1_readiness, 'issues.append((occurrence, "unproved_common_clock"))',
                        "pass", ready, ("foreign-clock", "unproved_common_clock")),
        "journal-registration": (lifecycle.replay_c1_journal,
                                 'recovery.extend((occurrence, "unregistered_journal_row") for occurrence in '
                                 'actual.keys() - assigned.keys() - internal)', "pass", journal,
                                 ("unregistered-tail", ("write-tail", "unregistered_journal_row"))),
        "reconnect-refusal": (lifecycle.replay_c1_reconnect, '0 <= observed_ns - offer["offered_ns"] <= C1_OPERATION_NS',
                              '0 <= observed_ns - offer["offered_ns"]', reconnect,
                              ("late-refusal", "reconnect-0", "reused_nonce")),
        "reconnect-sequence": (lifecycle.replay_c1_reconnect, 'row["sequence"] != 0', "False", reconnect,
                               ("nonzero-sequence", "reconnect-0", "unbound_reconnect_effect")),
        "reconnect-socket": (lifecycle.replay_c1_reconnect, 'or not fresh_socket', "or False", reconnect,
                             ("reused-socket", "reconnect-1", "unbound_reconnect_effect")),
        "pre-stop-owner": (venue.replay_c1_retirement, 'row["present_before_stop"] is not True', "False",
                           test_venue.test_c1_retirement_requires_complete_census_and_timely_refund,
                           ("unproved-pre-stop", "process-a", "pre_stop_ownership_unverified")),
        "settled-cadence": (venue.replay_c1_census, ' <= C1_CADENCE_NS):', '):',
                            test_venue.test_c1_r_missing_support_withholds_slope,
                            ("late-settled", "census_phase_or_cadence_mismatch")),
        "queue-offer-order": (venue.replay_c1_queue, "other != occurrence",
                             "list(offers).index(other) < list(offers).index(occurrence)",
                             test_venue.test_c1_queue_headroom_counts_structural_spans, ("later-offer", "offer-1")),
    }
    for label, predicate, fault in (
        ("occurrence", 'retirement_spec["occurrence"] == occurrence', "occurrence"),
        ("clock", 'retirement_spec["clock"] == clock', "clock"),
        ("stop", 'retirement_spec["stop_ns"] == stop.ns', "stop"),
        ("allocation", 'retirement_spec["allocation"] == {"resource_id": assignment.allocation.resource_id,\n'
                       '                                               "generation": assignment.allocation.generation}',
         "allocation"),
        ("charge", 'retirement["registered_charge_bytes"] == assignment.reserved_bytes', "charge"),
        ("span", 'drain == retirement["stop_to_retirement_ns"]', "drain"),
        ("before-effect", 'duration(effect, stop).ns is not None', "before-effect"),
    ):
        candidates[f"ready-drain-{label}"] = (lifecycle.replay_c1_readiness, predicate, "True", ready_drain, (fault,))
    candidates.update({
        "ready-drain-issue": (lifecycle.replay_c1_readiness,
                              'issues.append((assignment.allocation.resource_id, "retirement_outside_horizon"))',
                              "pass", ready_drain, ("occurrence",)),
        "ack-order": (lifecycle.replay_c1_journal, 'expected_order != list(acknowledged)', "False", journal,
                      ("reordered-ack", ("journal-a", "acknowledgement_order_mismatch"))),
        "reconnect-unassigned": (lifecycle.replay_c1_reconnect, 'observed.keys() - roster.keys()', '()',
                                 lifecycle_fixtures.test_c1_reconnect_rejects_unassigned_observation, ()),
        "sink-extra": (lifecycle.read_c1_receipt, 'name != manifest_path.name', 'False', sink_entries, ("root-extra",)),
        "sink-symlink": (lifecycle.read_c1_receipt, 'elif name != manifest_path.name or not stat.S_ISREG(mode):',
                         'elif not stat.S_ISLNK(mode) and (name != manifest_path.name or not stat.S_ISREG(mode)):',
                         sink_entries, ("root-symlink",)),
        "sink-component-extra": (lifecycle.read_c1_receipt, 'set(os.listdir(directory)) != {f"{run}.jsonl"}',
                                 'False', sink_entries, ("component-extra",)),
        "queue-ram-cap": (venue._c1_ram_boundary, 'min(20 * 1024 * 1024, memtotal_kib // 4)',
                          'memtotal_kib // 4', test_venue.test_c1_ram_floor_caps_host_fraction_at_twenty_gib, ()),
        "queue-resume": (venue.replay_c1_queue, '(row["tick_ns"] < resume) != before_resume', "False", queue_credit,
                         ("enqueue-at-resume", "offer-2", "invalid_fifo_enqueue")),
        "queue-enqueue-before-offer": (venue.replay_c1_queue, 'offers[wanted[0]]["offered_ns"] <= row["tick_ns"]',
                                       "True", queue_credit, ("enqueue-before-offer", "offer-1", "invalid_fifo_enqueue")),
        "queue-unassigned": (venue.replay_c1_queue, 'rows.keys() - offers.keys()', '()', queue_credit,
                             ("unassigned-receipt", "unknown-offer", "unassigned_queue_receipt")),
        "queue-clock": (venue.replay_c1_queue, 'evidence["clock"] == spec["clock"]', 'True', queue_credit,
                        ("foreign-clock", "paused-catalogue", "queue_clock_mismatch")),
        "queue-receipt-before-dequeue": (venue.replay_c1_queue, "receipt < dequeue", "False", queue_credit,
                                         ("early-receipt", "offer-1", "disposition_before_dequeue")),
        "queue-reserve-before-dequeue": (venue.replay_c1_queue, "ts[0] < dequeue", "False", queue_credit,
                                         ("reserve-before-dequeue", "reservation-1", "invalid_reservation_trace")),
        "queue-post-after-receipt": (venue.replay_c1_queue, "ts[2] > receipt", "False", queue_credit,
                                     ("recheck-after-receipt", "reservation-1", "invalid_reservation_trace")),
        "queue-late-refund": (venue.replay_c1_queue, '(result != "verified" and ts[4] > receipt)', 'False',
                              queue_credit, ("refund-after-refusal", "reservation-1", "invalid_reservation_trace")),
        "census-unassigned": (venue.replay_c1_census, 'cycles.keys() - {row["id"] for row in assigned}', '()', cycles,
                              ("extra", "cycle-45", "unassigned_census_cycle")),
        "census-missing": (venue.replay_c1_census, 'issues.append((identity, "missing_census_cycle"))', "pass", cycles,
                           ("missing", "cycle-44", "missing_census_cycle")),
        "census-clock": (venue.replay_c1_census, 'cycle["clock"] != spec["clock"]', 'False', cycles,
                         ("clock", "cycle-44", "census_phase_or_cadence_mismatch")),
    })
    function, before, after, oracle, args = candidates[mutant]
    oracle(*args)
    if oracle in (ready, ready_sink, ready_drain, sink_entries):
        # The reopened cuts are written once per independent probe.
        tmp_path = tmp_path / "mutated"
    source = inspect.getsource(function)
    assert source.count(before) == 1
    environment = function.__globals__.copy()
    exec(compile(source.replace(before, after), "<c1 review mutant>", "exec"), environment)
    monkeypatch.setattr(inspect.getmodule(function), function.__name__, environment[function.__name__])
    with pytest.raises(AssertionError):
        oracle(*args)


@pytest.mark.parametrize("cell_index", range(len(qual.C1_CELLS)))
def test_c1_qualification_requires_negative_for_each_cell(tmp_path, cell_index):
    negatives = ("ready-reversed-receipt", "queue-forgotten-refusal", "retirement-late",
                 "journal-omitted", "reconnect-accepted-stale", "rewind-after-stop")
    cas, manifest, controls, reader, runs = _c1_fixture_campaign(tmp_path, omitted=(negatives[cell_index],))
    cells = qual.qualify_c1(cas, manifest, controls, archive=reader, run_dirs=runs)["cells"]
    assert cells[qual.C1_CELLS[cell_index]]["status"] == "HOLD"
    assert all(value["status"] == "QUALIFIED_FIXTURE" for cell, value in cells.items()
               if cell != qual.C1_CELLS[cell_index])


@pytest.mark.parametrize(("cell_index", "metric", "value"), [
    (1, "refusals", ()), (2, "pss_slope", None), (3, "recovered", False), (4, "tail_frequency", None),
])
def test_c1_faulted_plant_must_prove_its_endpoint(monkeypatch, cell_index, metric, value):
    cell = qual.C1_CELLS[cell_index]
    fault = (("affected", "invalid_evidence"),)
    controls = {role: {"cell": cell, "role": role, "issues": () if role == "healthy" else fault,
                       "metrics": {metric: value} if role == "plant" else {}}
                for role in ("healthy", "plant", "negative")}
    replays = {role: {"cell": cell, "endpoint": "retirement", "issues": control["issues"], metric: value}
               for role, control in controls.items()}
    replays["plant"].update(offered=9, admitted=8, control="plant")
    monkeypatch.setattr(qual, "reopen_c1_cells", lambda *args, **kwargs: replays)
    result = qual.qualify_c1(None, None, controls)["cells"][cell]
    assert result["status"] == "HOLD" and result["mismatches"] == ("plant",)


@pytest.mark.parametrize(("actual", "expected"), [(False, 0), (1, True)])
def test_c1_control_metrics_distinguish_booleans_from_counts(monkeypatch, actual, expected):
    cell = qual.C1_CELLS[0]
    monkeypatch.setattr(qual, "reopen_c1_cells", lambda *args, **kwargs: {
        "healthy": {"cell": cell, "issues": (), "metric": actual},
    })
    controls = {"healthy": {"cell": cell, "role": "healthy", "issues": (), "metrics": {"metric": expected}}}
    assert qual.qualify_c1(None, None, controls)["cells"][cell]["mismatches"] == ("healthy",)


@pytest.mark.parametrize("issues", [[["", "reason"]], [["subject", ""]], [["subject", 1]], ["ab"], [["subject"]]])
def test_c1_controls_require_nonempty_subject_reason_pairs(monkeypatch, issues):
    cell = qual.C1_CELLS[0]
    monkeypatch.setattr(qual, "reopen_c1_cells", lambda *args, **kwargs: {
        "negative": {"cell": cell, "issues": ()},
    })
    controls = {"negative": {"cell": cell, "role": "negative", "issues": issues, "metrics": {}}}
    with pytest.raises(ValueError, match="negative:invalid_c1_control_issues"):
        qual.qualify_c1(None, None, controls)


def test_c1_census_keeps_existing_issue_when_sensitivity_fails(tmp_path, monkeypatch):
    from engine.safety import test_venue, venue

    spec, evidence = test_venue.c1_census_inputs("plant", "sub-threshold")
    result = venue.replay_c1_census(spec, evidence)
    original_issue = ("cycle-44", "existing_census_issue")
    result["issues"] = (original_issue,)
    monkeypatch.setattr(venue, "replay_c1_census", lambda *args: result)
    actual = _c1_reopen_fixture(tmp_path, qual.C1_CELLS[2], spec, evidence)
    assert actual["issues"] == (original_issue, ("block-plant", "retention_plant_below_sensitivity"))


def test_c1_reconnect_jsonl_uses_only_lf_as_a_record_boundary(tmp_path):
    from engine.custody.archive import _json
    from engine.custody.cas import CASError

    spec, evidence = lifecycle_fixtures.c1_reconnect_inputs(size=4)
    spec["tail"] = {"block": "burst", "arm": "a", "lease": "lease", "server_generation": "generation",
                    "producer": "oracle", "start_ns": 10, "end_ns": 100, "windows": []}
    raw = {"peers_jsonl_hex": (b"\r".join(map(_json, evidence["peers"])) + b"\n").hex()}
    with pytest.raises(CASError, match="reducer_failed") as failure:
        _c1_reopen_fixture(tmp_path, qual.C1_CELLS[4], spec, raw)
    assert str(failure.value.__cause__) == "invalid_json"
