"""Replay approved, synthetic native exports through the custody public API."""

import json

import pytest

from engine.contract.events import make_event
from engine.custody.archive import Archive, ArchiveError, ExportPolicy
from engine.upstream.adapters import SourceBinding, read_upstream, summarize


NULL = type(None)
AUTHORIZED_ACCEPTER = ("campaign", "owner")
SWARM_SCHEMA = "swarm.receipt.v1"
CALL_SCHEMA = "newton.call/v1"


class FixtureStore:
    def __init__(self, root):
        self.root = root
        self.policies, self.bindings = {}, {}
        self.cut_ids = []
        self.archive = None

    def register(self, source, producer, schema, keys, fields, rows, *, tail=b"", authority=False):
        path = self.root / (source + ".jsonl")
        path.write_bytes(b"".join(
            json.dumps({"schema": schema, **row}).encode() + b"\n" for row in rows
        ) + tail)
        self.policies[source] = ExportPolicy(path, producer, schema, {"schema": str, **fields}, keys)
        self.bindings[source] = SourceBinding("fixture-v1", "campaign", authority)

    def read(self):
        if self.archive is None:
            self.archive = Archive(
                self.root / "archive", self.policies, max_cut_bytes=8192, disk_reserve_bytes=1,
            )
            self.cut_ids = [
                self.archive.publish_cut(source, "g1")["cut_id"] for source in self.policies
            ]
        return read_upstream(
            self.archive, self.cut_ids, bindings=self.bindings, ingested_at_utc=50,
        )

    def swarm(self, source, rows, **kwargs):
        self.register(
            source, "swarm", SWARM_SCHEMA, ("wave_id", "slot_id", "attempt"), {
                "wave_id": str, "slot_id": str, "attempt": int, "outcome": str, "t_end_ms": int,
                "cost_micro_usd": (int, NULL), "cost_meaning": str, "cost_rem_pico": (int, NULL),
                "usage_norm": ({"cache_read": int, "total_in": int, "out": int}, NULL),
            }, rows, **kwargs,
        )

    def newton(self, source, rows):
        self.register(
            source, "newton-py", CALL_SCHEMA, ("row_id",), {
                "row_id": str, "session": str, "timestamp": str, "wall_ms": (int, float),
                "stdout_bytes": int, "stdout_lines": int, "rc": int, "capped": bool,
                "dispatch_key": str, "wave_id": str, "slot_id": str, "attempt": int,
            }, rows,
        )


@pytest.fixture
def store(tmp_path):
    return FixtureStore(tmp_path)


def receipt(**changes):
    return {
        "wave_id": "wave", "slot_id": "slot", "attempt": 1, "outcome": "done", "t_end_ms": 33,
        "cost_micro_usd": 10, "cost_meaning": "metered_spend_usd",
        "usage_norm": {"cache_read": 4, "total_in": 16, "out": 2},
        **changes,
    }


def lifecycle(event_id, kind, *, line=1, **changes):
    values = {
        "campaign_id": "campaign", "work_id": "task", "revision_id": "tree-a",
        **({"accepter": "owner", "acceptance_scope": "work"} if kind == "accepted"
           else {"consumer_id": "artifact-b", "consumption_witness": "review-receipt-c"}),
        **changes,
    }
    return make_event(
        kind=kind, producer="owner-export", producer_version="fixture-v1",
        native_schema="work.event.v1", native_key=event_id, native_row={"key": event_id, **values},
        attribution_grade="exact", closed=True, ingested_at_utc=51,
        source_digest="a" * 64, source_line=line,
        fields=values, field_origins={
            name: {"grade": "observed"} if value is not None
            else {"grade": "missing", "reason": "absent_from_fixture"}
            for name, value in values.items()
        },
    )


def test_closed_native_cuts_project_and_resolve_after_reindex(store):
    store.swarm("receipts", [receipt()])
    store.newton("calls", [{
        "row_id": "r1", "session": "thread-a", "timestamp": "1970-01-01T00:00:00.023256Z",
        "wall_ms": 3.25, "stdout_bytes": 44, "dispatch_key": "dispatch-a",
        "wave_id": "wave", "slot_id": "slot", "attempt": 1,
    }])
    store.register(
        "launches", "strategy", "rumbo.launch.v1", ("key",), {
            "key": str, "wave": str, "pack": {"sha256": str}, "strategy_sha256": str,
        }, [{"key": "launch-a", "wave": "logical", "pack": {"sha256": "a" * 64},
             "strategy_sha256": "b" * 64}],
    )
    store.register(
        "strategy", "strategy", "rumbo.row.v1", ("seq",), {
            "seq": int, "kind": str, "wave": str, "key": str, "rule": str,
            "subject": {"wave": str}, "detail": {"exit_state": str, "strategy_sha256": str},
        }, [{"seq": 8, "kind": "dispatch", "key": "dispatch-a", "wave": "logical"},
            {"seq": 9, "kind": "decision", "rule": "CLOSE", "subject": {"wave": "logical"},
             "detail": {"exit_state": "partial", "strategy_sha256": "b" * 64}}],
        authority=True,
    )
    store.register(
        "memory", "memory", "mem.unit.v2", ("id",), {
            "id": str, "status": str, "born_seq": int, "sync_generation": str, "journal_anchor": str,
        }, [{"id": "unit-a", "born_seq": 4, "status": "active",
             "sync_generation": "memory-gen-a", "journal_anchor": "journal-anchor-a"}],
    )
    ingestion = store.read()
    assert not ingestion.issues
    assert all(e.exact for e in ingestion.events)
    data = [e.as_dict() for e in ingestion.events]
    swarm, call, launch, dispatch, close, memory = data
    assert swarm["native_key"] == ["wave", "slot", 1]
    assert swarm["observed_at_utc"] == 33
    assert swarm["cache_read"] == 4
    assert swarm["field_origins"]["cache_read"]["source_field"] == "usage_norm.cache_read"
    assert call["native_key"] == "r1"
    assert call["observed_at_utc"] == 23
    assert call["wall_ms"] == 3.25
    assert launch["kind"] == "planned" and launch["pack_sha256"] == "a" * 64
    assert dispatch["kind"] == "dispatched" and dispatch["dispatch_key"] == call["dispatch_key"]
    assert close["kind"] == "wave_closed" and close["reason"] == "partial"
    assert memory["kind"] == "memory_synced" and memory["revision_id"] == "memory-gen-a"

    store.archive.reindex()
    assert store.read() == ingestion
    original = store.archive.row(memory["source_digest"], memory["source_line"])
    assert original["row"]["journal_anchor"] == "journal-anchor-a"


def test_duplicate_attempt_copies_count_once_but_retry_and_other_wave_count(store):
    first = receipt()
    store.swarm("ledger", [first, receipt(attempt=2), receipt(wave_id="other-wave")])
    store.swarm("receipt-copy", [first])
    summary = summarize(store.read())
    assert summary["attempts"] == 3
    assert summary["exact_by_schema"][SWARM_SCHEMA] == 3
    assert summary["total_cost_micro_usd"] == 30
    assert not summary["conflicts"]


def test_conflicting_attempt_copies_have_both_coordinates_and_count_neither(store):
    store.swarm("ledger", [receipt(), receipt(attempt=2)])
    store.swarm("receipt-copy", [receipt(cost_micro_usd=20)])
    summary = summarize(store.read())
    assert summary["attempts"] == 1
    assert summary["observed_attempt_identities"] == 2
    assert summary["total_cost_micro_usd"] is None
    (copies,) = summary["conflicts"].values()
    assert {row["cost_micro_usd"] for row in copies} == {10, 20}
    assert len({row["source_digest"] for row in copies}) == 2
    assert all(row["native_key"] == ["wave", "slot", 1] for row in copies)


def test_shared_newton_thread_cannot_supply_an_exact_attempt_join(store):
    base = {"session": "same-thread", "wall_ms": 5, "stdout_bytes": 2}
    store.newton("calls", [
        {**base, "row_id": "r1", "dispatch_key": "spec-only"},
        {**base, "row_id": "r2"},
        {**base, "row_id": "r3", "dispatch_key": "dispatch-a", "wave_id": "wave",
         "slot_id": "slot", "attempt": 2},
    ])
    ingestion = store.read()
    first, second, bound = [e.as_dict() for e in ingestion.events]
    assert first["native_key"] == "r1" and second["native_key"] == "r2"
    assert first["session_id"] == second["session_id"] == bound["session_id"]
    assert first["attribution_reason"] == second["attribution_reason"] == "thread_overlap_only"
    assert first["coverage_status"] == second["coverage_status"] == "PARTIAL"
    assert bound["coverage_status"] == "EXACT"
    assert summarize(ingestion)["exact_by_schema"][CALL_SCHEMA] == 1


def test_null_and_zero_price_and_missing_usage_remain_distinct(store):
    store.swarm("receipts", [
        receipt(cost_micro_usd=None, cost_rem_pico=0, usage_norm=None),
        receipt(attempt=2, cost_micro_usd=0, usage_norm=None),
        receipt(attempt=3, cost_micro_usd=15),
    ])
    ingestion = store.read()
    part = ingestion.events[0].as_dict()
    assert part["cost_micro_usd"] is None
    assert part["field_origins"]["cost_micro_usd"] == {
        "grade": "missing", "reason": "producer_value_missing",
    }
    assert ingestion.events[1].as_dict()["field_origins"]["cost_micro_usd"]["grade"] == "observed"
    result = summarize(ingestion)
    assert result["priced_attempts"] == 2
    assert result["missing_price_attempts"] == 1
    assert result["total_cost_micro_usd"] is None
    assert result["known_cost_micro_usd_by_meaning"] == {"metered_spend_usd": 15}
    assert result["cache_share"] == 0.25 and result["cache_covered_attempts"] == 1


def test_usage_and_prices_are_not_mixed_across_accounting_meanings(store):
    store.swarm("receipts", [
        receipt(usage_norm={"cache_read": 4, "total_in": 16, "out": 2}),
        receipt(attempt=2, cost_meaning="list_price_value_usd",
                usage_norm={"cache_read": 20, "total_in": 24, "out": 2}),
    ])
    result = summarize(store.read())
    assert result["known_cost_micro_usd_by_meaning"] == {
        "metered_spend_usd": 10, "list_price_value_usd": 10,
    }
    assert result["total_cost_micro_usd"] is None
    assert result["cache_share"] == 24 / 40


def test_acceptance_and_named_consumption_join_at_exact_revision(store):
    store.swarm("receipts", [receipt(), receipt(attempt=2)])
    ingestion = store.read()
    accepted = [
        lifecycle("accept-a", "accepted"),
        lifecycle("accept-retry", "accepted", revision_id="tree-b"),
        lifecycle("accept-foreign-owner", "accepted", work_id="other", accepter="intruder"),
        lifecycle("accept-wave", "accepted", work_id="wave", acceptance_scope="wave"),
    ]
    use_cases = [
        lifecycle("bare", "used_downstream", consumption_witness=None),
        lifecycle("unscoped", "used_downstream", consumer_id=None),
        lifecycle("wrong-revision", "used_downstream", revision_id="tree-unaccepted"),
        lifecycle("wrong-campaign", "used_downstream", campaign_id="other-campaign"),
        lifecycle("missing-coordinate", "used_downstream", line=None),
    ]
    result = summarize(ingestion, lifecycle_events=accepted + use_cases, authorized_accepters={AUTHORIZED_ACCEPTER})
    assert result["accepted_work"] == 1
    assert result["used_work"] == 0
    valid = [lifecycle("used-a", "used_downstream"),
             lifecycle("used-retry", "used_downstream", revision_id="tree-b")]
    result = summarize(ingestion, lifecycle_events=accepted + use_cases + valid, authorized_accepters={AUTHORIZED_ACCEPTER})
    assert result["accepted_work"] == result["used_work"] == 1


def test_partial_tail_and_nonterminal_attempt_stay_visible(store):
    store.swarm("ledger", [receipt(), receipt(attempt=2, outcome="running")], tail=b'{"attempt"')
    ingestion = store.read()
    summary = summarize(ingestion)
    assert summary["attempts"] == 1
    assert summary["inexact_identities"] == 1
    assert summary["total_cost_micro_usd"] is None
    assert summary["cut_issues"] == [{"cut_id": store.cut_ids[0], "reason": "partial_final_row"}]
    assert ingestion.events[1].as_dict()["attribution_reason"] == "attempt_terminal_unproven"


def test_slot_mark_is_inexact_and_authoritative_mark_keeps_append_identity(store):
    common = {"wave_id": "wave", "slot_id": "slot", "label": "useful"}
    exact = {**common, "attempt": 2, "revision_id": "commit-a"}
    for source, authority, rows in [
        ("journal", True, [common, exact, exact]), ("mirror", False, [exact]),
    ]:
        store.register(
            source, "swarm", "swarm.mark.v1", ("wave_id", "slot_id"), {
                "wave_id": str, "slot_id": str, "attempt": int, "revision_id": str, "label": str,
            }, rows, authority=authority,
        )
    ingestion = store.read()
    assert [e.exact for e in ingestion.events] == [False, True, True, False]
    assert len({e.event_id for e in ingestion.events}) == 4
    assert summarize(ingestion)["accepted_work"] == 0


def test_memory_unit_alone_does_not_claim_a_successful_sync(store):
    store.register(
        "memory", "memory", "mem.unit.v2", ("id",),
        {"id": str, "status": str, "born_seq": int, "sync_generation": str},
        [{"id": "unit-a", "born_seq": 4, "status": "active", "sync_generation": "memory-gen-a"}],
    )
    (unit,) = store.read().events
    record = unit.as_dict()
    assert record["unit_id"] == "unit-a"
    assert record["kind"] == "tool_observed"
    assert record["attribution_reason"] == "sync_generation_or_journal_anchor_missing"
    assert not unit.exact


def _c1_cas(root, cuts, **spec_changes):
    from engine.custody.c1_ipc_frames import FIXTURE_SCHEMA
    from engine.custody.cas import EvidenceCAS

    root.mkdir()
    cas = EvidenceCAS(root)
    schedule = cuts["schedule"]
    spec = dict(schema=FIXTURE_SCHEMA, run=schedule["run"], clock=schedule["clock"],
                cell=schedule["cell"], sources={
                    role: {"owner": cut["owner"], "producer_version": "fixture-v1"}
                    for role, cut in cuts.items()
                })
    spec.update(spec_changes)
    operands = [cas.put(json.dumps(cut).encode()) for cut in cuts.values()]
    return cas, cas.bind("c1", operands, spec)


def _c1_lifecycle(root, cuts, missing, *, shifted=None, refusal_outcome=None, refusal_retirement=False):
    from engine.lifecycle.stages import BOUNDARY_FIELDS, BOUNDARY_REQUIRED, NATIVE_SCHEMA

    clock = cuts["schedule"]["clock"]
    expected = cuts["schedule"]["rows"][0]
    expected.update(image_id="image", service_id="service", operation_id="business", reserved_bytes=10)
    output = cuts["product"]["rows"][0]
    terminal = cuts["witness"]["rows"][0]
    stages = [
        ("schedule", "queued", expected["due_ns"], {}),
        ("product", "admitted", output["admission_ns"], {}),
        ("product", "request_queued", output["admission_ns"], {}),
        ("product", "dispatched", output["work_ns"], {"operation_id": "business"}),
        ("product", "returned", output["work_end_ns"], {"operation_id": "business"}),
        ("witness", "verified_effect", terminal["terminal_ns"],
         {"operation_id": "business", "oracle_ok": True}),
        ("schedule", "finished", terminal["terminal_ns"] + 1, {"outcome": "completed"}),
        ("witness", "retired", terminal["retired_ns"],
         {"process_gone": True, "lease_released": True, "resources_settled": True}),
    ]
    if refusal_outcome is not None:
        stages = [stages[0], ("schedule", "finished", terminal["terminal_ns"], {"outcome": refusal_outcome}),
                  *(stages[-1:] if refusal_retirement else [])]
    paths = {}
    for role in cuts:
        selected = [(stage, tick, details) for owner, stage, tick, details in stages
                    if owner == role and stage != missing]
        if not selected:
            continue
        path = root / (role + ".jsonl")
        with path.open("w") as stream:
            for stage, tick, details in selected:
                row = dict(schema=NATIVE_SCHEMA, row_id=f"{role}-{stage}",
                           attempt_id=expected["occurrence_id"], stage=stage, profile="ssh",
                           producer=role, resource_id=expected["session"], generation=expected["generation"],
                           tick_ns=tick + (stage == shifted), clock=clock, **details)
                stream.write(json.dumps(row) + "\n")
        paths[role] = ExportPolicy(path, role, NATIVE_SCHEMA, BOUNDARY_FIELDS, ("row_id",),
                                   BOUNDARY_REQUIRED)
    archive = Archive(root / "archive", paths, max_cut_bytes=8192, disk_reserve_bytes=1)
    ids = [archive.publish_cut(role, "run")["cut_id"] for role in paths]
    return archive, ids


def _c1_sink_fixture(root, *, fault=None, changes=None, env=None, generation=1, components=("core.serve",)):
    from hashlib import sha256

    def digest(data):
        return sha256(data).hexdigest()

    component, run_id, build = components[0], "run", "a" * 40
    corr = {"capsule_id": "session-0", "incarnation": generation, "proposal_id": "business"}
    base = dict(schema="vp.meas.row.v0", component=component, run_id=run_id,
                clock="monotonic", pid=1, build=build)
    rows = [
        dict(base, kind="run_open", seq=0, t_mono_ns=1,
             argv_sha256="b" * 64, config_sha256="c" * 64),
        dict(base, kind="span", seq=1, t_mono_ns=2, name="dispatch", dur_ns=1, corr=corr),
        dict(base, kind="run_close", seq=2, t_mono_ns=3, rows=3, status="ok"),
    ]
    if fault == "missing_close":
        rows[-1].pop("rows")
    if changes:
        changes(rows)
    for seq, row in enumerate(rows):
        row.update(seq=seq, t_mono_ns=seq + 1)
    if "rows" in rows[-1]:
        rows[-1]["rows"] = len(rows)
    files, builds, paths = {}, {}, []
    for name in components:
        relative = f"{name}/{run_id}.jsonl"
        path = root / relative
        path.parent.mkdir(parents=True)
        data = b"".join(json.dumps({**row, "component": name}, sort_keys=True,
                                   separators=(",", ":")).encode() + b"\n" for row in rows)
        path.write_bytes(data.replace(b"dispatch", b"changed_") if fault == "changed_bytes" else data)
        files[relative] = {"sha256": digest(data), "rows": len(rows)}
        builds[name] = build
        paths.append(path)
    manifest = dict(status="OPEN" if fault == "open" else "CLOSED", env={} if env is None else env,
                    files=files)
    encoded = json.dumps(manifest).encode()
    manifest_path = root / f"{run_id}.manifest.json"
    manifest_path.write_bytes(encoded)
    return {
        "registration": dict(run_id=run_id, manifest_sha256=digest(encoded), builds=builds),
        "receipt": rows[1], "paths": (*paths, manifest_path),
    }


def _bind_c1_sink(expected, output, receipt):
    from engine.contract.events import _canonical, _digest

    expected.update(operation_id="business", sink_component=receipt["component"], sink_span=receipt["name"])
    if "corr" in receipt:
        expected["sink_corr"] = receipt["corr"]
    output.update(sink_component=receipt["component"], sink_seq=receipt["seq"],
                  sink_row_digest=_digest(_canonical(receipt)))


@pytest.mark.parametrize("missing", [None, "finished", "verified_effect", "retired", "sink_correlation"])
def test_c1_occurrence_reopens_assignment_effect_and_retirement(tmp_path, missing):
    from engine.contract.events import _canonical, _digest
    from engine.custody.c1_ipc_frames import IPC
    from engine.custody.test_c1_ipc_frames import fixture
    from engine.upstream.adapters import replay_c1_fixture

    cuts = fixture(IPC)
    sink = _c1_sink_fixture(tmp_path / "sink")
    receipt = sink["receipt"]
    expected_corr = receipt["corr"] if missing != "sink_correlation" else {"proposal_id": "foreign"}
    cuts["schedule"]["rows"][0].update(sink_component=receipt["component"], sink_span=receipt["name"],
                                       sink_corr=expected_corr)
    cuts["product"]["rows"][0].update(sink_component=receipt["component"], sink_seq=receipt["seq"],
                                      sink_row_digest=_digest(_canonical(receipt)))
    archive, ids = _c1_lifecycle(tmp_path, cuts, missing)
    cas, manifest = _c1_cas(tmp_path / "cas", cuts, lifecycle_cut_ids=ids, sink=sink["registration"])
    if missing == "sink_correlation":
        with pytest.raises(ArchiveError, match="c1_sink_occurrence_unbound"):
            replay_c1_fixture(cas, manifest, "c1", archive=archive, run_dir=tmp_path / "sink")
        return
    result = replay_c1_fixture(cas, manifest, "c1", archive=archive, run_dir=tmp_path / "sink")
    assert result["assigned"] == 1
    assert any(event.as_dict()["native_key"] == ["run", 1] for event in result["sink_events"])
    assert {row.as_dict()["producer"] for row in result["events"]} == {"schedule", "product", "witness"}
    assert all(row.as_dict()["occurrence_id"] == "work-0" for row in result["events"])
    assert all(row.as_dict()["generation"] == 1 for row in result["events"])
    attempt = result["lifecycle"].attempts["work-0"]
    if missing is None:
        assert attempt.verified_success and attempt.settled and attempt.retained_charge_bytes == 0
        assert result["verified"] == 1 and result["assigned_p95"]["value_ns"] == 11
    else:
        expected = "missing_lifecycle_terminal" if missing == "finished" else "unverified_lifecycle"
        assert result["dispositions"]["work-0"] == expected
        assert result["coverage"] == "INCOMPLETE" and result["verified"] == 0
        assert not attempt.verified_success
        assert result["assigned_p95"]["value_ns"] is None


@pytest.mark.parametrize("fault,reason", [
    ("same_owner", "c1_independent_owner_required"),
    ("foreign_clock", "c1_unbound_cut"),
    ("partial_cut", "c1_unbound_cut"),
    ("missing_client", None),
])
def test_c1_rejects_missing_or_foreign_witness(tmp_path, fault, reason):
    from engine.custody.c1_ipc_frames import IPC
    from engine.custody.test_c1_ipc_frames import fixture
    from engine.upstream.adapters import replay_c1_fixture

    cuts = fixture(IPC)
    witness = cuts["witness"]
    if fault == "same_owner":
        witness["owner"] = cuts["product"]["owner"]
    elif fault == "foreign_clock":
        witness["clock"] = "elsewhere"
    elif fault == "partial_cut":
        witness["status"] = "OPEN"
    else:
        witness["rows"].clear()
    cas, manifest = _c1_cas(tmp_path / "cas", cuts)
    if reason:
        with pytest.raises(ArchiveError, match=reason):
            replay_c1_fixture(cas, manifest, "c1")
    else:
        result = replay_c1_fixture(cas, manifest, "c1")
        assert result["dispositions"] == {"work-0": "missing_witness_terminal"}
        assert result["verified"] == 0


@pytest.mark.parametrize("fault", ["partial_envelope", "corrupt_reader_digest", "interrupted_export"])
def test_c1_fault_plants_reopen_against_external_rosters(tmp_path, fault):
    from engine.custody.c1_ipc_frames import EXPORT, FRAME, IPC
    from engine.custody.test_c1_ipc_frames import fixture, partial
    from engine.upstream.adapters import replay_c1_fixture

    cell = {"partial_envelope": IPC, "corrupt_reader_digest": FRAME, "interrupted_export": EXPORT}[fault]
    cuts = fixture(cell)
    if cell == IPC:
        partial(cuts)
    elif cell == FRAME:
        cuts["witness"]["rows"][0]["rgb_sha256"] = "0" * 64
    else:
        cuts["product"]["rows"][0].update(status="interrupted", sealed_ns=None, archive_sha256=None)
        cuts["witness"]["rows"][0].update(archive_hex="5b", status=fault)
    cas, manifest = _c1_cas(tmp_path / "cas", cuts)
    result = replay_c1_fixture(cas, manifest, "c1")
    key = ("work-0", "reader") if cell == FRAME else "work-0"
    assert result["dispositions"] == {key: fault}
    assert result["coverage"] == "INCOMPLETE" and result["assigned"] == 1 and result["verified"] == 0


@pytest.mark.parametrize("fault,reason", [
    ("healthy", None), ("open", "c1_sink_unclosed"),
    ("wrong_build", "c1_sink_stream_binding"), ("changed_bytes", "c1_sink_stream_digest"),
    ("manifest_substitution", "c1_sink_manifest_digest"), ("missing_close", "c1_sink_close"),
])
def test_c1_sink_is_read_only_and_externally_bound(tmp_path, fault, reason):
    from engine.upstream.adapters import read_c1_sink

    fixture = _c1_sink_fixture(tmp_path, fault=fault)
    pin = fixture["registration"]
    component, build = next(iter(pin["builds"].items()))
    args = dict(run_id=pin["run_id"],
                manifest_sha256="0" * 64 if fault == "manifest_substitution" else pin["manifest_sha256"],
                bindings={component: SourceBinding("d" * 40 if fault == "wrong_build" else build)})
    before = [path.read_bytes() for path in fixture["paths"]]
    if reason:
        with pytest.raises(ArchiveError, match=reason):
            read_c1_sink(tmp_path, **args)
    else:
        out = read_c1_sink(tmp_path, **args)
        assert out["streams"] == {component: "ok"} and len(out["events"]) == 3
        assert {e.as_dict()["source_line"] for e in out["events"]} == {1, 2, 3}
    assert [path.read_bytes() for path in fixture["paths"]] == before


@pytest.mark.parametrize("stage", ["queued", "admitted", "dispatched", "returned", "verified_effect", "retired"])
def test_c1_lifecycle_boundaries_match_original_cuts(tmp_path, stage):
    from engine.custody.c1_ipc_frames import IPC
    from engine.custody.test_c1_ipc_frames import fixture
    from engine.upstream.adapters import replay_c1_fixture

    cuts = fixture(IPC)
    archive, ids = _c1_lifecycle(tmp_path, cuts, None, shifted=stage)
    cas, manifest = _c1_cas(tmp_path / "cas", cuts, lifecycle_cut_ids=ids)
    with pytest.raises(ArchiveError, match="c1_lifecycle_boundary_mismatch"):
        replay_c1_fixture(cas, manifest, "c1", archive=archive)


def test_c1_closed_loop_rechecks_lifecycle_retirement(tmp_path):
    from engine.custody.c1_ipc_frames import IPC
    from engine.custody.test_c1_ipc_frames import fixture
    from engine.upstream.adapters import replay_c1_fixture

    cuts = fixture(IPC, count=2, mode="closed")
    cuts["schedule"]["rows"][1].update(
        image_id="image", service_id="service", operation_id="business", reserved_bytes=10)
    archive, ids = _c1_lifecycle(tmp_path, cuts, "retired")
    cas, manifest = _c1_cas(tmp_path / "cas", cuts, lifecycle_cut_ids=ids)
    with pytest.raises(ArchiveError, match="c1_closed_loop_early_offer"):
        replay_c1_fixture(cas, manifest, "c1", archive=archive)


@pytest.mark.parametrize("outcome,missing,unsettled,reason,settled", [
    ("refused", None, False, "partial_envelope", True),
    ("completed", None, False, "unverified_lifecycle", False),
    ("unsupported", None, False, "unverified_lifecycle", True),
    ("refused", None, True, "unverified_lifecycle", False),
    ("refused", "finished", False, "missing_lifecycle_terminal", False),
])
def test_c1_partial_ipc_requires_a_settled_refusal(tmp_path, outcome, missing, unsettled, reason, settled):
    from engine.custody.c1_ipc_frames import IPC
    from engine.custody.test_c1_ipc_frames import fixture, partial
    from engine.upstream.adapters import replay_c1_fixture

    cuts = fixture(IPC)
    partial(cuts)
    archive, ids = _c1_lifecycle(tmp_path, cuts, missing, refusal_outcome=outcome, refusal_retirement=unsettled)
    cas, manifest = _c1_cas(tmp_path / "cas", cuts, lifecycle_cut_ids=ids)
    result = replay_c1_fixture(cas, manifest, "c1", archive=archive)
    attempt = result["lifecycle"].attempts["work-0"]
    assert attempt.outcome == (None if missing else outcome)
    assert not attempt.admitted and attempt.settled is settled
    assert result["dispositions"] == {"work-0": reason}
    assert (result["assigned"], result["verified"]) == (1, 0)


@pytest.mark.parametrize("fault,reason", [
    ("negative_generation", "c1_unbound_occurrence"),
    ("missing_service", "c1_invalid_lifecycle_assignment"),
    ("bad_reservation", "c1_invalid_lifecycle_assignment"),
    ("null_reservation", "c1_invalid_lifecycle_assignment"),
    ("string_reservation", "c1_invalid_lifecycle_assignment"),
    ("empty_version", "c1_role_binding"),
    ("null_version", "c1_role_binding"),
    ("missing_sink_field", "c1_sink_registration"),
    ("bad_builds", "c1_sink_registration"),
    ("bad_build_value", "c1_sink_registration"),
])
def test_c1_malformed_bindings_raise_archive_errors(tmp_path, fault, reason):
    from engine.custody.c1_ipc_frames import IPC
    from engine.custody.test_c1_ipc_frames import fixture
    from engine.upstream.adapters import replay_c1_fixture

    cuts = fixture(IPC)
    archive, ids = _c1_lifecycle(tmp_path, cuts, None)
    row = cuts["schedule"]["rows"][0]
    spec = {"lifecycle_cut_ids": ids}
    if fault == "negative_generation":
        row["generation"] = -1
    elif fault == "missing_service":
        row.pop("service_id")
    elif fault.endswith("_reservation"):
        row["reserved_bytes"] = {"bad_reservation": -1, "null_reservation": None,
                                 "string_reservation": "10"}[fault]
    elif fault.endswith("_version"):
        spec["sources"] = {role: {"owner": cut["owner"], "producer_version": "fixture-v1"}
                           for role, cut in cuts.items()}
        spec["sources"]["schedule"]["producer_version"] = "" if fault == "empty_version" else None
    else:
        sink = _c1_sink_fixture(tmp_path / "sink")["registration"]
        if fault == "missing_sink_field":
            sink.pop("run_id")
        elif fault == "bad_builds":
            sink["builds"] = []
        else:
            sink["builds"] = {"core.serve": ""}
        spec["sink"] = sink
    cas, manifest = _c1_cas(tmp_path / "cas", cuts, **spec)
    with pytest.raises(ArchiveError, match=reason):
        replay_c1_fixture(cas, manifest, "c1", archive=archive, run_dir=tmp_path / "sink")


@pytest.mark.parametrize("spec", [None, []])
def test_c1_rejects_nonobject_recompute_specs(tmp_path, monkeypatch, spec):
    from engine.custody.c1_ipc_frames import IPC
    from engine.custody.test_c1_ipc_frames import fixture
    from engine.upstream.adapters import replay_c1_fixture

    cas, manifest = _c1_cas(tmp_path / "cas", fixture(IPC))
    manifest["verdicts"]["c1"]["recompute_spec"] = spec
    with pytest.raises(ArchiveError, match="invalid_binding"):
        replay_c1_fixture(cas, manifest, "c1")
    # Exercise the adapter's own type check with verification stubbed.
    monkeypatch.setattr(cas, "verify", lambda _: True)
    with pytest.raises(ArchiveError, match="c1_invalid_spec"):
        replay_c1_fixture(cas, manifest, "c1")


@pytest.mark.parametrize("fault", [
    None, "partial_envelope", "missing_corr", "capsule_id", "incarnation", "proposal_id",
    "error", "killed", "bad_digest", "reused_row", "forged_refusal", "null_sink_claim",
])
def test_c1_sink_binds_only_admitted_occurrences_to_owned_correlations(tmp_path, fault):
    from engine.custody.c1_ipc_frames import IPC
    from engine.custody.test_c1_ipc_frames import fixture, partial
    from engine.upstream.adapters import replay_c1_fixture

    def change(rows):
        if fault == "missing_corr":
            rows[1].pop("corr")
        elif fault in foreign:
            rows[1]["corr"][fault] = foreign[fault]
        elif fault in ("error", "killed"):
            rows[-1]["status"] = fault

    foreign = {"capsule_id": "foreign", "incarnation": 999, "proposal_id": "other"}
    two = fault == "partial_envelope"
    cuts = fixture(IPC, count=2 if two or fault == "reused_row" else 1)
    if two or fault in ("forged_refusal", "null_sink_claim"):
        partial(cuts)
    sink = _c1_sink_fixture(tmp_path / "sink", changes=change, generation=2 if two else 1)
    receipt = sink["receipt"]
    output = cuts["product"]["rows"][-1]
    if fault == "forged_refusal":
        output.update(sink_component="foreign", sink_seq=999, sink_row_digest="0" * 64)
    elif fault == "null_sink_claim":
        output["sink_seq"] = None
    else:
        _bind_c1_sink(cuts["schedule"]["rows"][-1], output, receipt)
        if fault == "bad_digest":
            output["sink_row_digest"] = "0" * 64
        if fault == "reused_row":
            for cut in cuts.values():
                cut["rows"][1]["generation"] = 1
            _bind_c1_sink(cuts["schedule"]["rows"][0], cuts["product"]["rows"][0], receipt)
    cas, manifest = _c1_cas(tmp_path / "cas", cuts, sink=sink["registration"])
    if fault in foreign or fault in ("error", "killed", "bad_digest", "reused_row", "forged_refusal", "null_sink_claim"):
        with pytest.raises(ArchiveError, match="c1_sink_occurrence_unbound"):
            replay_c1_fixture(cas, manifest, "c1", run_dir=tmp_path / "sink")
        return
    result = replay_c1_fixture(cas, manifest, "c1", run_dir=tmp_path / "sink")
    if fault == "missing_corr":
        assert result["dispositions"] == {"work-0": "missing_sink_correlation"}
        assert result["verified"] == 0 and result["assigned"] == 1
        assert result["coverage"] == "INCOMPLETE" and result["assigned_p95"]["value_ns"] is None
        assert result["stage_timings"] == {}
        assert result["sink_coverage_gaps"] == {("core.serve", 1): "dispatch"}
        event, = (event for event in result["sink_events"] if event.as_dict()["source_line"] == 2)
        assert not event.exact and event.as_dict()["attribution_reason"] == "missing_sink_correlation"
    elif two:
        assert result["dispositions"] == {"work-0": "partial_envelope", "work-1": "verified"}
        assert result["assigned"] == 2 and result["verified"] == 1
    else:
        assert result["dispositions"] == {"work-0": "verified"}


@pytest.mark.parametrize("fault", [None, "false_admission", "missing_corr", "foreign_corr", "unbound"])
def test_c1_frame_sink_reconciles_every_reader_without_admission_field(tmp_path, fault):
    from engine.custody.c1_ipc_frames import FRAME
    from engine.custody.test_c1_ipc_frames import fixture
    from engine.upstream.adapters import replay_c1_fixture

    def change(rows):
        if fault == "missing_corr":
            rows[1].pop("corr")

    cuts = fixture(FRAME)
    expected, = cuts["schedule"]["rows"]
    output, = cuts["product"]["rows"]
    witness, = cuts["witness"]["rows"]
    expected["readers"].append("reader-2")
    expected["reader_holders"]["reader-2"] = ["mapping-2"]
    cuts["witness"]["rows"].append({**witness, "reader": "reader-2", "released": ["mapping-2"]})
    del output["admitted"]
    sink = _c1_sink_fixture(tmp_path / "sink", changes=change)
    if fault != "unbound":
        _bind_c1_sink(expected, output, sink["receipt"])
    if fault in ("false_admission", "foreign_corr", "unbound"):
        output["admitted"] = False
    if fault == "foreign_corr":
        expected["sink_corr"] = {"proposal_id": "foreign"}
    cas, manifest = _c1_cas(tmp_path / "cas", cuts, sink=sink["registration"])
    if fault in ("foreign_corr", "unbound"):
        with pytest.raises(ArchiveError, match="c1_sink_occurrence_unbound"):
            replay_c1_fixture(cas, manifest, "c1", run_dir=tmp_path / "sink")
        return
    result = replay_c1_fixture(cas, manifest, "c1", run_dir=tmp_path / "sink")
    missing = fault == "missing_corr"
    assert result["dispositions"] == {
        ("work-0", reader): "missing_sink_correlation" if missing else "verified"
        for reader in expected["readers"]
    }
    counts = result["assigned"], result["verified"], result["verified_rgb_bytes"]
    assert counts == ((2, 0, 0) if missing else (2, 2, 6))
    assert result["all_reader_elapsed_ns"] == {"work-0": None if missing else 8}
    assert len(result["stage_timings"]) == (0 if missing else 2)


@pytest.mark.parametrize("kind", ["export", "timing"])
@pytest.mark.parametrize("bind", [True, False])
def test_c1_export_and_timing_require_sink_binding(tmp_path, kind, bind):
    from engine.custody.c1_ipc_frames import EXPORT
    from engine.custody.test_c1_ipc_frames import fixture, timing
    from engine.upstream.adapters import replay_c1_fixture

    cuts = fixture(EXPORT) if kind == "export" else timing(False, count=1)
    output, = cuts["product"]["rows"]
    if kind == "export":
        del output["admitted"]
    sink = _c1_sink_fixture(tmp_path / "sink")
    if bind:
        _bind_c1_sink(cuts["schedule"]["rows"][0], output, sink["receipt"])
    cas, manifest = _c1_cas(tmp_path / "cas", cuts, sink=sink["registration"])
    if bind:
        result = replay_c1_fixture(cas, manifest, "c1", run_dir=tmp_path / "sink")
        assert result["dispositions"] == {"work-0": "verified"}
    else:
        with pytest.raises(ArchiveError, match="c1_sink_occurrence_unbound"):
            replay_c1_fixture(cas, manifest, "c1", run_dir=tmp_path / "sink")


@pytest.mark.parametrize("fault", [None, "missing_collector", "missing_op", "reused_op"])
def test_c1_timing_reopens_cas_with_distinct_collector_operations(tmp_path, fault):
    from engine.custody.c1_ipc_frames import TIMING
    from engine.custody.test_c1_ipc_frames import timing
    from engine.upstream.adapters import replay_c1_fixture

    cuts = timing(False, count=1)
    if fault == "missing_collector":
        cuts.pop("collector")
    elif fault == "missing_op":
        cuts["collector"]["rows"][1].pop("op")
    elif fault == "reused_op":
        cuts["collector"]["rows"][1]["op"] = "queued"
    cas, manifest = _c1_cas(tmp_path / "cas", cuts)
    if fault:
        reason = {"missing_collector": "c1_role_binding", "missing_op": "c1_unbound_event_key",
                  "reused_op": "c1_duplicate_occurrence"}[fault]
        with pytest.raises(ArchiveError, match=reason):
            replay_c1_fixture(cas, manifest, "c1")
    else:
        result = replay_c1_fixture(cas, manifest, "c1")
        assert result["verified"] == result["collector"]["emitted"] == 1
        assert {tuple(event.as_dict()["native_key"]) for event in result["events"]
                if event.as_dict()["producer"] == "collector"} == {
            ("run", "collector", "work-0", operation) for operation in ("queued", "drain", "emitted")
        }


@pytest.mark.parametrize("fault", [None, "missing_binding", "duplicate_event"])
def test_c1_sink_reopens_two_registered_components(tmp_path, monkeypatch, fault):
    from engine.upstream import adapters

    pin = _c1_sink_fixture(tmp_path, components=("core.serve", "adapter"))["registration"]
    bindings = {name: SourceBinding(version) for name, version in pin["builds"].items()}
    kwargs = dict(run_id=pin["run_id"], manifest_sha256=pin["manifest_sha256"], bindings=bindings)
    if fault == "missing_binding":
        del bindings["adapter"]
        with pytest.raises(ArchiveError, match="c1_sink_unclosed"):
            adapters.read_c1_sink(tmp_path, **kwargs)
    elif fault == "duplicate_event":
        add = adapters.EventLedger.add

        def add_twice(ledger, event):
            if event.as_dict()["producer"] == "adapter":
                add(ledger, event)
            return add(ledger, event)

        monkeypatch.setattr(adapters.EventLedger, "add", add_twice)
        with pytest.raises(ArchiveError, match="c1_sink_duplicate_event"):
            adapters.read_c1_sink(tmp_path, **kwargs)
    else:
        result = adapters.read_c1_sink(tmp_path, **kwargs)
        assert result["streams"] == dict.fromkeys(bindings, "ok")
        assert {(event.as_dict()["producer"], event.as_dict()["native_key"][1])
                for event in result["events"]} == {(name, seq) for name in bindings for seq in range(3)}


@pytest.mark.parametrize("fault,reason", [
    ("home_path", "HOME_PATH"), ("key_like", "KEY_LIKE"),
    ("p95", "DERIVED_FIELD"), ("rate", "DERIVED_FIELD"),
    ("argv_sha256", "ROW_FIELDS"), ("config_sha256", "ROW_FIELDS"),
    ("open_corr", "CORR_POSITION"), ("close_corr", "CORR_POSITION"),
    ("counter_corr", "CORR_EMPTY"), ("gauge_corr", "CORR_VALUE"), ("censored_corr", "CORR_KEY"),
    ("counter", "ROW_TYPE"), ("gauge", "ROW_FIELDS"), ("censored", "CENSORED_REASON"),
    ("decreasing_counter", "c1_sink_counter_decrease"), (None, None),
])
def test_c1_sink_checks_all_native_row_kinds(tmp_path, fault, reason):
    from engine.upstream.adapters import read_c1_sink

    def change(rows):
        opened, span, closed = rows
        base = {field: span[field] for field in ("schema", "component", "run_id", "clock", "pid", "build")}
        counter = dict(base, kind="counter", name="frames", value=2, corr={"lane": "mcp"})
        gauge = dict(base, kind="gauge", name="memory", value=3, unit="KiB", corr={"incarnation": 1})
        censored = dict(base, kind="censored", name="wait", reason="timeout", corr={"capsule_id": "a"})
        rows[2:2] = [counter, gauge, censored]
        if fault == "home_path":
            span["corr"]["capsule_id"] = "/home/fixture"
        elif fault == "key_like":
            span["corr"]["capsule_id"] = "sk" + "-synthetic"
        elif fault in ("p95", "rate"):
            span[fault] = 4
        elif fault in ("argv_sha256", "config_sha256"):
            opened.pop(fault)
        elif fault in ("open_corr", "close_corr"):
            (opened if fault == "open_corr" else closed)["corr"] = {"lane": "cli"}
        elif fault == "counter_corr":
            counter["corr"] = {}
        elif fault == "gauge_corr":
            gauge["corr"]["incarnation"] = -1
        elif fault == "censored_corr":
            censored["corr"] = {"foreign_key": "x"}
        elif fault == "counter":
            counter["value"] = True
        elif fault == "gauge":
            gauge.pop("unit")
        elif fault == "censored":
            censored["reason"] = "unknown"
        elif fault == "decreasing_counter":
            rows.insert(3, {**counter, "value": 1})

    pin = _c1_sink_fixture(tmp_path, changes=change)["registration"]
    args = dict(run_id=pin["run_id"], manifest_sha256=pin["manifest_sha256"],
                bindings={name: SourceBinding(version) for name, version in pin["builds"].items()})
    if reason:
        with pytest.raises(ArchiveError, match=reason):
            read_c1_sink(tmp_path, **args)
    else:
        result = read_c1_sink(tmp_path, **args)
        assert len(result["events"]) == 6 and all(event.exact for event in result["events"])


@pytest.mark.parametrize("env,reason", [
    ({"VP_MEAS_ARM": "A"}, None), ([], "c1_sink_manifest_env"),
    ({"FOREIGN": "A"}, "c1_sink_manifest_env"), ({"VP_MEAS_ARM": 1}, "c1_sink_manifest_env"),
    ({"VP_MEAS_DIR": "/home/fixture"}, "HOME_PATH"),
])
def test_c1_sink_validates_manifest_environment(tmp_path, env, reason):
    from engine.upstream.adapters import read_c1_sink

    pin = _c1_sink_fixture(tmp_path, env=env)["registration"]
    args = dict(run_id=pin["run_id"], manifest_sha256=pin["manifest_sha256"],
                bindings={name: SourceBinding(version) for name, version in pin["builds"].items()})
    if reason:
        with pytest.raises(ArchiveError, match=reason):
            read_c1_sink(tmp_path, **args)
    else:
        assert len(read_c1_sink(tmp_path, **args)["events"]) == 3


@pytest.mark.parametrize("function,original,replacement,control,args", [
    ("_replay_c1_sink", '== (assigned.get("session"), assigned["generation"], assigned.get("operation_id"))',
     '== (corr.get("capsule_id"), corr.get("incarnation"), corr.get("proposal_id"))',
     test_c1_sink_binds_only_admitted_occurrences_to_owned_correlations, ("incarnation",)),
    ("replay_c1_fixture", "if boundary is not None and boundary.tick_ns != tick:", "if False:",
     test_c1_lifecycle_boundaries_match_original_cuts, ("dispatched",)),
    ("replay_c1_fixture", 'if reason == "verified" and not attempt.verified_success:', "if False:",
     test_c1_closed_loop_rechecks_lifecycle_retirement, ()),
    ("_replay_c1_sink", 'replay["streams"][component] == "ok"', "True",
     test_c1_sink_binds_only_admitted_occurrences_to_owned_correlations, ("error",)),
    ("_replay_c1_sink", 'native["native_row_digest"] == row.get("sink_row_digest")', "True",
     test_c1_sink_binds_only_admitted_occurrences_to_owned_correlations, ("bad_digest",)),
    ("_replay_c1_sink", "key not in linked", "True",
     test_c1_sink_binds_only_admitted_occurrences_to_owned_correlations, ("reused_row",)),
    ("replay_c1_fixture", 'elif reason == "partial_envelope" and (', "elif False and (",
     test_c1_partial_ipc_requires_a_settled_refusal,
     ("unsupported", None, False, "unverified_lifecycle", True)),
    ("replay_c1_fixture", "if cell == FRAME:\n            for (occurrence, _)",
     "if False:\n            for (occurrence, _)",
     test_c1_frame_sink_reconciles_every_reader_without_admission_field, ("missing_corr",)),
    ("_replay_c1_sink", "(key[0] if isinstance(key, tuple) else key)", "key",
     test_c1_frame_sink_reconciles_every_reader_without_admission_field, ("missing_corr",)),
    ("replay_c1_fixture", 'TIMING_ROLES if spec.get("cell") == TIMING else ROLES', "ROLES",
     test_c1_timing_reopens_cas_with_distinct_collector_operations, (None,)),
    ("replay_c1_fixture", 'key += (row.get("op"),)', "pass",
     test_c1_timing_reopens_cas_with_distinct_collector_operations, (None,)),
])
def test_c1_replay_controls_kill_weakened_rules(monkeypatch, tmp_path, function, original, replacement, control, args):
    from engine.custody.test_c1_ipc_frames import weaken
    from engine.upstream import adapters

    weaken(monkeypatch, getattr(adapters, function), original, replacement)
    with pytest.raises((AssertionError, ArchiveError, pytest.fail.Exception)):
        control(tmp_path, *args)
