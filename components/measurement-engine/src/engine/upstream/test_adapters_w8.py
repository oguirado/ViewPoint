"""Offline snapshots of the W8 anchor allowlist and discriminating controls."""

import json

from engine.upstream.adapters import Ingestion, summarize
from engine.upstream.test_adapters import FixtureStore, lifecycle


# Allowlisted fields from L1b-sol/submit.json and receipts/slot_001.receipt.json,
# the L1b-sol, L1c-native-cu-full and L1c-packet-doc-fix supervisor logs, and
# w10-ember/run.json. Immutable literals keep the tests independent of the host corpus.
SUBMIT = r'''{
  "wave_id": "69381c8a264d474d",
  "code": "OK",
  "rc": 0,
  "accepted": true,
  "submission_status": "accepted",
  "dispatch_key": "vptools-L1b-sol-5b604536fce5"
}'''
WAVES = r'''[
  {
    "wave_id": "69381c8a264d474d",
    "code": "E_EXPECT",
    "partial": true,
    "rc": 3,
    "reason": "missing_seed",
    "lanes_done": 1,
    "lanes_failed": 2,
    "lanes_no_pude": 0
  },
  {
    "wave_id": "fb67df736a864403",
    "code": "E_EXPECT",
    "partial": false,
    "rc": 3,
    "reason": "missing_seed",
    "lanes_done": 1,
    "lanes_failed": 0,
    "lanes_no_pude": 0
  },
  {
    "wave_id": "ad50714239584603",
    "code": "E_EXPECT",
    "partial": false,
    "rc": 3,
    "reason": "missing_seed",
    "lanes_done": 1,
    "lanes_failed": 0,
    "lanes_no_pude": 0
  },
  {
    "wave_id": "d72e4da9a8e9472f",
    "code": "OK",
    "partial": false,
    "rc": 0,
    "lanes_total": 24,
    "lanes_done": 24,
    "lanes_failed": 0,
    "lanes_no_pude": 0,
    "lanes_done_ids": [
      "slot_001",
      "slot_008",
      "slot_012",
      "slot_002",
      "slot_010",
      "slot_004",
      "slot_007",
      "slot_006",
      "slot_003",
      "slot_005",
      "slot_018",
      "slot_011",
      "slot_009",
      "slot_013",
      "slot_016",
      "slot_019",
      "slot_014",
      "slot_017",
      "slot_023",
      "slot_015",
      "slot_024",
      "slot_022",
      "slot_021",
      "slot_020"
    ],
    "lanes_failed_ids": [],
    "lanes_no_pude_ids": []
  }
]'''
WARM_RECEIPT = r'''{
  "wave_id": "69381c8a264d474d",
  "slot_id": "slot_001",
  "attempt": 1,
  "phase": "warm",
  "outcome": "done",
  "code": "OK",
  "cause": null,
  "worker_rc": 0,
  "rc": 0,
  "t_start_ms": 1795437243374,
  "t_end_ms": 1795440158798,
  "lanes_total": 3,
  "usage_norm": {
    "cache_read": 20134400,
    "cache_write": 0,
    "out": 62176,
    "total_in": 20333403,
    "uncached_in": 199003
  }
}'''
EMBER_COMMON = r'''{
  "wave_id": "d72e4da9a8e9472f",
  "attempt": 1,
  "outcome": "done",
  "code": "OK",
  "cause": null,
  "worker_rc": 0,
  "rc": 0,
  "lanes_total": 24
}'''
USAGE_NAMES = ('uncached_in', 'cache_read', 'cache_write', 'total_in', 'out')
EMBER_RECEIPTS = (('slot_001', 1795414870974, 1795414891412, 94121, 83444, 0, 177565, 7606),
 ('slot_008', 1795414892119, 1795414924487, 98832, 174568, 0, 273400, 11623),
 ('slot_012', 1795414892104, 1795414927114, 99319, 174824, 0, 274143, 6413),
 ('slot_002', 1795414892070, 1795414929878, 122214, 390096, 0, 512310, 11642),
 ('slot_010', 1795414892149, 1795414931256, 108324, 280540, 0, 388864, 11542),
 ('slot_004', 1795414892063, 1795414934695, 98302, 360144, 0, 458446, 7328),
 ('slot_007', 1795414892084, 1795414937956, 99974, 361040, 0, 461014, 11216),
 ('slot_006', 1795414892056, 1795414939274, 99311, 355536, 0, 454847, 5529),
 ('slot_003', 1795414892078, 1795414947911, 97977, 808212, 0, 906189, 6040),
 ('slot_005', 1795414892097, 1795414950149, 63038, 833288, 0, 896326, 7153),
 ('slot_018', 1795414892162, 1795414952128, 128053, 927252, 0, 1055305, 10005),
 ('slot_011', 1795414892090, 1795414953943, 91021, 1037436, 0, 1128457, 7174),
 ('slot_009', 1795414892112, 1795414954620, 92175, 613420, 0, 705595, 17820),
 ('slot_013', 1795414892128, 1795414961673, 142491, 1466980, 0, 1609471, 11647),
 ('slot_016', 1795414892142, 1795414964690, 135563, 1761344, 0, 1896907, 9877),
 ('slot_019', 1795414892204, 1795414969440, 105593, 1507136, 0, 1612729, 8015),
 ('slot_014', 1795414892183, 1795414971688, 114772, 944520, 0, 1059292, 6770),
 ('slot_017', 1795414892169, 1795414972891, 138094, 1629388, 0, 1767482, 10809),
 ('slot_023', 1795414892196, 1795414977602, 134546, 1517004, 0, 1651550, 12582),
 ('slot_015', 1795414892135, 1795414983177, 122701, 1761204, 0, 1883905, 13133),
 ('slot_024', 1795414892212, 1795414987244, 133162, 2015132, 0, 2148294, 12884),
 ('slot_022', 1795414892190, 1795414988861, 96882, 2093584, 0, 2190466, 12217),
 ('slot_021', 1795414892176, 1795415014945, 141912, 3013308, 0, 3155220, 12636),
 ('slot_020', 1795414892155, 1795415095371, 145949, 6837472, 0, 6983421, 16592))


NULL = type(None)
WAVE_FIELDS = {
    "wave_id": str, "code": str, "partial": bool, "rc": int, "accepted": bool,
    "dispatch_key": str, "submission_status": str, "reason": str, "status": str,
    "t_start_ms": (int, NULL), "t_end_ms": (int, NULL), "not_launched_why": (str, NULL),
    **{name: (int, NULL) for name in (
        "lanes_total", "lanes_requested", "lanes_launched", "lanes_not_launched",
        "lanes_done", "lanes_failed", "lanes_no_pude", "lanes_censored",
    )},
    **{name: ([str], NULL) for name in ("lanes_done_ids", "lanes_failed_ids", "lanes_no_pude_ids")},
}
RECEIPT_FIELDS = {
    "wave_id": str, "slot_id": str, "attempt": int, "phase": str, "outcome": str, "code": str,
    "rc": int, "cause": (str, NULL), "worker_rc": (int, NULL), "launched": (bool, NULL),
    "t_start_ms": (int, NULL), "t_end_ms": (int, NULL), "not_launched_why": (str, NULL),
    "lanes_total": int, "work_id": str, "revision_id": (str, NULL),
    "usage_norm": ({name: int for name in USAGE_NAMES}, NULL),
}
CONTROL = {
    "wave_id": "control-wave", "slot_id": "slot_001", "attempt": 1,
    "work_id": "work-a", "revision_id": "revision-a",
}
AUTHORITY = {("campaign", "owner")}


def register_waves(store, source, rows):
    store.register(source, "swarm", "swarm.wave.v1", ("wave_id",), WAVE_FIELDS, rows)


def register_receipts(store, source, rows):
    store.register(
        source, "swarm", "swarm.receipt.v1", ("wave_id", "slot_id", "attempt"), RECEIPT_FIELDS, rows,
    )


def test_closed_anchor_lifecycle(tmp_path):
    store = FixtureStore(tmp_path)
    submit = json.loads(SUBMIT)
    waves = json.loads(WAVES)
    warm = json.loads(WARM_RECEIPT)
    ember_common = json.loads(EMBER_COMMON)
    ember = [
        {**ember_common, "slot_id": slot, "t_start_ms": start, "t_end_ms": end,
         "usage_norm": dict(zip(USAGE_NAMES, usage))}
        for slot, start, end, *usage in EMBER_RECEIPTS
    ]
    register_waves(store, "submit", [submit])
    register_waves(store, "close", waves)
    register_receipts(store, "warm", [warm])
    register_receipts(store, "ember", ember[:12])
    register_receipts(store, "ember-remainder", ember[12:])

    ingestion = store.read()
    assert not ingestion.issues
    assert all(event.exact for event in ingestion.events)
    dispatch, *remaining = [event.as_dict() for event in ingestion.events]
    closures = remaining[:len(waves)]
    warm_event, *ember_events = remaining[len(waves):]
    assert dispatch["kind"] == "dispatched" and dispatch["submission_status"] == "accepted"
    assert dispatch["dispatch_key"] == submit["dispatch_key"]
    assert dispatch["native_key"] == [warm["wave_id"], "submit"]
    assert closures[0]["native_key"] == warm["wave_id"]
    for row, native in zip(closures, waves):
        assert row["kind"] == "wave_closed"
        assert all(row[key] == value for key, value in native.items())
        for absent in ("t_start_ms", "t_end_ms", "lanes_launched", "not_launched_why"):
            assert row[absent] is None
            assert row["field_origins"][absent] == {
                "grade": "missing", "reason": "producer_value_missing",
            }
    assert [row["reason"] for row in closures[:3]] == ["missing_seed"] * 3
    assert closures[-1]["lanes_done"] == len(ember_events) == 24
    assert closures[-1]["lanes_failed_ids"] == []
    assert closures[-1]["field_origins"]["lanes_failed_ids"] == {
        "grade": "observed", "source_field": "lanes_failed_ids",
    }
    assert {row["slot_id"] for row in ember_events} == set(closures[-1]["lanes_done_ids"])
    for row, native in zip([warm_event, *ember_events], [warm, *ember]):
        assert row["kind"] == "attempt_finished"
        assert row["native_key"] == [native["wave_id"], native["slot_id"], native["attempt"]]
        assert row.get("revision_id") is None
        assert row["launched"] is None
        assert row["field_origins"]["launched"]["grade"] == "missing"
        assert row["field_origins"]["cause"] == {
            "grade": "missing", "reason": "producer_value_missing", "source_field": "cause",
        }
        for field in ("worker_rc", "t_start_ms", "t_end_ms", "lanes_total"):
            assert row[field] == native[field]
            assert row["field_origins"][field] == {"grade": "observed", "source_field": field}
        assert row["out"] == native["usage_norm"]["out"]

    summary = summarize(ingestion)
    assert summary["attempts"] == 25
    assert summary["prelaunch_refusals"] == 0
    assert not summary["conflicts"]
    assert {row["wave_id"] for row in summary["wave_throughput"]} == {r["wave_id"] for r in waves}
    for row in summary["wave_throughput"]:
        assert row["elapsed_ms"] is row["accepted_per_wave_hour"] is row["used_per_wave_hour"] is None
    ingestion_before_reindex = ingestion.events
    store.archive.reindex()
    assert store.read().events == ingestion_before_reindex


def test_prelaunch_refusal(tmp_path):
    store = FixtureStore(tmp_path)
    # The budget contrast uses the producer's rc/cause/explicit-null worker_rc signature.
    refused = {**CONTROL, "outcome": "no_pude", "rc": 6, "cause": "budget_reached", "worker_rc": None}
    started = {
        **refused, "attempt": 2, "outcome": "failed", "launched": True,
        "worker_rc": 6, "t_start_ms": 10, "t_end_ms": 20,
    }
    missing_seed = {
        **CONTROL, "attempt": 3, "outcome": "failed", "launched": False,
        "not_launched_why": "missing_seed", "worker_rc": None,
    }
    register_receipts(store, "contrasts", [refused, started, missing_seed])
    register_receipts(store, "repeat", [refused])
    ingestion = store.read()
    budget, failure, seed, duplicate = (event.as_dict() for event in ingestion.events)
    assert budget["event_id"] == duplicate["event_id"]
    assert budget["launched"] is None and budget["worker_rc"] is None
    assert budget["kind"] == seed["kind"] == "tool_observed"
    assert budget["cause"] == "budget_reached"
    assert budget["field_origins"]["worker_rc"]["grade"] == "missing"
    assert seed["launched"] is False and seed["not_launched_why"] == "missing_seed"
    assert seed["field_origins"]["launched"] == {"grade": "observed", "source_field": "launched"}
    assert failure["kind"] == "attempt_finished" and failure["worker_rc"] == 6
    assert failure["field_origins"]["worker_rc"] == {"grade": "observed", "source_field": "worker_rc"}
    summary = summarize(ingestion)
    assert summary["prelaunch_refusals"] == 2
    assert summary["attempts"] == summary["observed_attempt_identities"] == 1
    assert summarize(Ingestion(ingestion.events, ())) == summary


def test_duplicate_terminal(tmp_path):
    store = FixtureStore(tmp_path)
    warm = json.loads(WARM_RECEIPT)
    register_receipts(store, "receipt", [warm])
    register_receipts(store, "retry-and-first-receipt", [{**warm, "attempt": 2}, warm])
    ingestion = store.read()
    first, retry, repeated = ingestion.events
    assert first.event_id == repeated.event_id != retry.event_id
    assert first.claim_digest == repeated.claim_digest
    assert first.as_dict()["source_digest"] != repeated.as_dict()["source_digest"]
    assert first.as_dict()["source_line"] == 1 and repeated.as_dict()["source_line"] == 2
    summary = summarize(ingestion)
    assert summary["attempts"] == summary["observed_attempt_identities"] == 2
    assert not summary["conflicts"]

    other = FixtureStore(tmp_path / "other")
    other.root.mkdir()
    register_receipts(other, "original", [{**warm, "revision_id": "revision-a"}])
    register_receipts(other, "divergent", [{**warm, "revision_id": "revision-b"}])
    result = summarize(other.read())
    assert result["attempts"] == 0
    assert len(result["conflicts"]) == 1


def test_missing_revision_or_use(tmp_path):
    def setup(name, *, revision, end=3_600_010):
        root = tmp_path / name
        root.mkdir()
        store = FixtureStore(root)
        register_waves(store, "close", [{
            "wave_id": CONTROL["wave_id"], "status": "done", "t_start_ms": 10, "t_end_ms": end,
            "lanes_done": 1, "lanes_done_ids": [CONTROL["slot_id"]],
        }])
        register_receipts(store, "terminal", [{
            **CONTROL, "revision_id": revision, "outcome": "done", "launched": True, "worker_rc": 0,
        }])
        return store.read()

    def reduce(ingestion, *events):
        return summarize(ingestion, lifecycle_events=events, authorized_accepters=AUTHORITY)

    complete = setup("complete", revision=CONTROL["revision_id"])
    missing_revision = setup("missing-revision", revision=None)
    missing_window = setup("missing-window", revision=CONTROL["revision_id"], end=None)
    accept = lifecycle("accept", "accepted", **CONTROL)
    use = lifecycle("use", "used_downstream", **CONTROL)
    wrong_attempt = lifecycle("wrong-attempt", "used_downstream", **{**CONTROL, "attempt": 2})
    wrong_wave = lifecycle("wrong-wave", "used_downstream", **{**CONTROL, "wave_id": "other-wave"})
    wrong_slot = lifecycle("wrong-slot", "used_downstream", **{**CONTROL, "slot_id": "slot_002"})
    wrong_revision = lifecycle("wrong-revision", "used_downstream", **{**CONTROL, "revision_id": "other"})
    no_witness = lifecycle("no-witness", "used_downstream", consumption_witness=None, **CONTROL)

    missing = reduce(missing_revision, accept, use)["wave_throughput"][0]
    assert missing["accepted_per_wave_hour"] is missing["used_per_wave_hour"] is None
    missing = reduce(missing_window, accept, use)["wave_throughput"][0]
    assert missing["accepted_per_wave_hour"] is missing["used_per_wave_hour"] is None

    separate_acceptance = reduce(complete, accept, wrong_attempt, wrong_wave, wrong_slot, wrong_revision, no_witness)
    assert separate_acceptance["used_work"] == 0
    missing = separate_acceptance["wave_throughput"][0]
    assert missing["accepted_per_wave_hour"] == 1
    assert missing["used_revisions"] is missing["used_per_wave_hour"] is None

    matched = reduce(complete, accept, use, use)
    assert matched["used_work"] == 1
    wave = matched["wave_throughput"][0]
    assert wave["accepted_revisions"] == wave["used_revisions"] == [("work-a", "revision-a")]
    assert wave["accepted_per_wave_hour"] == wave["used_per_wave_hour"] == 1
