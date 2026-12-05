"""Venue acceptance fixtures. Each plant has a clean sibling on the same revision."""

from hashlib import sha256
import itertools
import json
import os
from pathlib import Path

import pytest

from engine.custody.archive import Archive, ExportPolicy
from engine.safety import venue
from engine.safety.witness import Witness
from engine.trials.pairs import publish, read


def digest(label):
    return sha256(label.encode()).hexdigest()


def _pins(inputs):
    return {key: value.digest for key, value in inputs.items()}


def _evidence(tmp_path, phase="calibration"):
    owner = "measurement-owner"
    observer = "independent-observer"
    boot = "fixture-boot"
    clock = "monotonic.fixture-boot"
    owner_process = {"pid": 20, "start_ticks": 21, "cgroup_inode": 22, "invocation": "owner-invocation"}
    owner_identity = list(venue._identity(owner_process))
    line = itertools.count(1)

    def source(producer):
        return {"cut_id": digest(f"cut-{producer}"), "digest": digest(f"object-{producer}"),
                "line": next(line)}

    guards = venue._seal(venue.GUARDS, {
        "owner": owner, "observer": observer, "capture": "separate-capture",
        "incumbent_observer": "main-tools", "guard_ids": ["guard.admitted", "guard.completed"],
    })
    plan = {
        "run_id": f"run-venue-{phase}", "owner": owner, "phase": phase,
        "origin": "fixture", "clock": clock, "route_sha256": digest("route"),
        "protocol_sha256": digest("lv12-protocol"), "max_poll_gap_ns": 100,
        "max_clock_tick_ns": 10, "max_sentinel_lag_ns": 100,
        "seed": 1287, "max_blocks": 32, "exclusions": ["foreign_activity", "acquisition_interrupted"],
        "helper_affinity": {kind: [2] for kind in venue._HELPERS},
    }
    incumbent = venue._seal(venue.INCUMBENT, {
        "owner": owner, "producer": "main-tools", "route_sha256": plan["route_sha256"],
        "protocol_sha256": plan["protocol_sha256"], "guards_sha256": guards.digest,
        "origin": "fixture", "control_run_id": "r7-control-01", "status": "COMPLETE",
        "raw_stages_sha256": digest("fixture-r7-stages"),
        "repeatability_sha256": digest("fixture-r7-repeatability"), "source": source("incumbent"),
    })
    work = {"frames": ["f0", "f1"], "calls": ["c0", "c1", "c2"], "seed": 730,
            **{key: digest(key) for key in venue._MATCH if key.endswith("_sha256")}}
    kinds = ["aa"] if phase == "calibration" else ["aa", "holdout"]
    blocks = [
        {"block_id": f"{mode}-{design}-{kind}-{index}", "workload": "mesh", "fixture": "mesh-flat",
         "load": "L0", "backend": "native", "epoch": "epoch-1", "core_class": "X925",
         "venue": mode, "design": design, "kind": kind, "session_id": f"session-{mode}-{design}",
         "lease_id": f"lease-{mode}", "work": work}
        for mode, design, kind, index in itertools.product(
            ("loaded", "quiet"), ("crossover", "fresh"), kinds, range(4))
    ]
    registration = venue.register(plan, blocks, guards=guards, incumbent=incumbent)
    binding = {"boot": boot, "clock": clock, "clock_tick_ns": 1, "time_ns_inode": 12,
               "owner_identity": owner_identity, "source": source(observer)}
    leases = [
        {"lease_id": f"lease-{mode}", "run_id": plan["run_id"], "owner": owner, "boot": boot,
         "clock": clock, "owner_identity": owner_identity, "venue": mode, "core_class": "X925",
         "issued_ns": 1, "expires_ns": 100000, "quiet_start_ns": 1,
         "quiet_deadline_ns": 100000, "source": source(observer)}
        for mode in ("loaded", "quiet")
    ]
    capture = {"run_id": plan["run_id"], "registration_sha256": registration.digest,
               "producer": "separate-capture", "origin": "fixture", "blocks": []}
    observed = {"run_id": plan["run_id"], "registration_sha256": registration.digest,
                "producer": observer, "origin": "fixture", "blocks": [],
                "binding": binding, "leases": leases}
    now = 10
    next_pid = itertools.count(101)
    with Witness(tmp_path / f"{phase}.sqlite", owner=owner, observer=observer, clock_domain=clock,
                 clock_ns=lambda: now, max_capacity_age_ns=2000) as witness:
        witness.grant_clearance(owner, custody_intact=True)
        for block in registration.record(venue.REGISTRATION)["blocks"]:
            claimed = {"block_id": block["block_id"], "slots": [], "exclusion": None}
            proof = {"block_id": block["block_id"], "slots": [], "exclusion_event": None}
            capture["blocks"].append(claimed)
            observed["blocks"].append(proof)
            for leg in block["legs"]:
                for role in ("slot_id", "sentinel_id"):
                    slot_id = leg[role]
                    sentinel = role == "sentinel_id"
                    attempt_id = leg["sentinel_attempt_id"] if sentinel else leg["attempt_id"]
                    env = slot_id
                    if block["design"] == "fresh" and not sentinel:
                        env = f"{block['block_id']}.{leg['side']}"
                    env = f"{phase}.{env}"
                    pid = next(next_pid)
                    process = {"pid": pid, "start_ticks": pid + 20, "cgroup_inode": pid + 21,
                               "invocation": f"invocation-{pid}"}
                    placement = [16, 17, 18, 19] if block["venue"] == "quiet" else [5, 6, 7, 8, 9, 15]
                    identity = venue.witness_process_identity(boot, process)
                    now += 5
                    witness.observe_capacity(owner, available_bytes=24 * 1024**3, observed_ns=now)
                    witness.reserve_and_dispatch(owner, attempt_id, lambda: None, process_identity=identity,
                                                 generation=process["start_ticks"], reserved_bytes=1)
                    new_start = sentinel or block["design"] == "crossover" or leg["first_on_side"]
                    snapshots = []
                    for offset in (1, 12, 24):
                        snapshots.append({
                            "ns": now + offset, "source": source(observer), "boot": boot,
                            "clock": clock, "clock_tick_ns": 1, "time_ns_inode": 12,
                            "lease_id": block["lease_id"], "owner_process": owner_process,
                            "process": dict(process), "affinity": placement[:], "effective_cpus": placement[:],
                            "helpers": {kind: [2] for kind in ("launcher", "observer", "reducer", "ledger")},
                            "reset_id": f"reset-{env}", "reset_verified": new_start, "drained": True,
                            "state": {key: work.get(key, digest(key)) for key in venue._STATE},
                            "parada": False, "quiet_verified": True,
                            "counters": {key: offset if key == "competing_cpu_ns" else None
                                         for key in venue._COUNTERS},
                            **{key: f"{key}.{env}" for key in venue._RESOURCE_IDS},
                        })
                    exposure = "A" if sentinel else leg["exposure"]
                    common = {"slot_id": slot_id, "work": work, "exposure": exposure,
                              **{key: leg[key] for key in ("side", "period", "predecessor")}}
                    claimed["slots"].append({
                        **common, "calls": [
                            {"call_id": call_id, "start_ns": now + 2 + i * 5,
                             "end_ns": now + 6 + i * 5 + int(i == 2), "clock": clock,
                             "source": source("capture")}
                            for i, call_id in enumerate(work["calls"])
                        ],
                    })
                    proof["slots"].append({
                        **common, "snapshots": snapshots,
                        "history": {"source": source(observer), "complete": True,
                                    "b_since_reset": exposure == "B", "b_ever": exposure == "B",
                                    "contamination_declared": False},
                    })
                    now += 25
                    witness.observe_drain(observer, attempt_id, {
                        "process_identity": identity, "generation": process["start_ticks"],
                        "observed_ns": now, "clock_domain": clock, "process_retired": True,
                        "leases_released": True, "resources_settled": True,
                    })
                    witness.close_attempt(owner, attempt_id)
        journal = venue.seal_witness(witness)
    return {
        "registration": registration, "guards": guards, "incumbent": incumbent,
        "capture": venue._seal(venue.CAPTURE, capture),
        "observations": venue._seal(venue.OBSERVATIONS, observed), "journal": journal,
    }


@pytest.fixture(scope="module")
def inputs(tmp_path_factory):
    return _evidence(tmp_path_factory.mktemp("venue"))


def _mutate(inputs, name, change):
    changed = inputs[name].record()
    change(changed)
    return {**inputs, name: venue._seal(changed["schema"], changed)}


def _slot(record, quiet=False, sentinel=False):
    mode = "quiet" if quiet else "loaded"
    block = next(row for row in record["blocks"] if row["block_id"].startswith(mode))
    return block["slots"][int(sentinel)]


def test_balanced_blind_calibration_and_deterministic_replay(inputs, tmp_path):
    pins = _pins(inputs)
    receipt = venue.verify(inputs, pins=pins)
    assert venue.verify_receipt(receipt, inputs, pins=pins) == receipt
    record = receipt.record(venue.RECEIPT)
    assert record["status"] == "FIXTURE"
    assert record["phase"] == "calibration"
    assert record["inputs"] == pins
    assert len(record["blocks"]) == 16
    assert len(record["strata"]) == 4
    for stratum in record["strata"]:
        cell = [r for r in record["blocks"] if r["block_id"] in stratum["aa_blocks"]]
        assert {(row["order"], row["legs"][0]["side"]) for row in cell} == {
            ("ABBA", "left"), ("ABBA", "right"), ("BAAB", "left"), ("BAAB", "right"),
        }
        for block in cell:
            assert all(leg["exposure"] == "A" for leg in block["legs"] + block["sentinels"])
            assert block["legs"][0]["latencies_ns"] == [4, 4, 5]
    assert publish(tmp_path, receipt) == publish(tmp_path, receipt)
    assert read(tmp_path, receipt.digest) == receipt
    forged = venue._seal(venue.RECEIPT, {**record, "status": "READY"})
    with pytest.raises(venue.VenueError, match="venue.binding.receipt"):
        venue.verify_receipt(forged, inputs, pins=pins)


@pytest.mark.parametrize(("name", "change", "reason"), [
    ("observations", lambda row: _slot(row)["snapshots"][-1]["process"].update(start_ticks=2000),
     "venue.ownership.recycled_pid"),
    ("observations", lambda row: _slot(row)["snapshots"][-1]["owner_process"].update(start_ticks=2000),
     "venue.ownership.recycled_pid"),
    ("observations", lambda row: _slot(row)["snapshots"][-1].update(boot="old-boot"),
     "venue.ownership.boot"),
    ("observations", lambda row: row["leases"][0].update(expires_ns=1), "venue.lease.stale_or_foreign"),
    ("observations", lambda row: row["leases"][0].update(run_id="foreign-run"),
     "venue.lease.stale_or_foreign"),
    ("observations", lambda row: row["leases"][1].update(quiet_deadline_ns=1), "venue.deadline.quiet"),
    ("observations", lambda row: _slot(row)["snapshots"][1].update(affinity=[0]), "venue.affinity.measured"),
    ("observations", lambda row: _slot(row, quiet=True)["snapshots"][1]["helpers"].update(ledger=[16]),
     "venue.affinity.helpers"),
    ("observations", lambda row: _slot(row)["snapshots"][1].update(time_ns_inode=999), "venue.clock.domain"),
    ("observations", lambda row: _slot(row)["snapshots"][1].update(ns=99999), "venue.clock.poll_gap"),
    ("observations", lambda row: _slot(row)["history"].update(contamination_declared=True),
     "venue.independence.declared_contamination"),
    ("observations", lambda row: _slot(row)["history"].update(b_since_reset=True),
     "venue.independence.undeclared_contamination"),
    ("observations", lambda row: _slot(row, sentinel=True)["history"].update(b_ever=True),
     "venue.independence.undeclared_contamination"),
    ("observations", lambda row: _slot(row)["snapshots"][0].update(reset_verified=False),
     "venue.independence.reset"),
    ("capture", lambda row: row["blocks"][0].update(exclusion={"rule": "foreign_activity"}),
     "venue.exclusion.forged"),
    ("capture", lambda row: _slot(row)["calls"].pop(), "venue.schedule.calls"),
    ("journal", lambda row: row["rows"][0].update(observer="unowned-journal"), "venue.witness.binding"),
    ("journal", lambda row: row["rows"][2].update(kind="refused"), "venue.witness.lifecycle"),
])
def test_named_negative_contrast(inputs, name, change, reason):
    altered = _mutate(inputs, name, change)
    with pytest.raises(venue.VenueError) as raised:
        venue.verify(altered, pins=_pins(altered))
    assert raised.value.diagnosis["predicate"] == reason
    assert venue.verify(inputs, pins=_pins(inputs)).record()["status"] == "FIXTURE"


def test_run_bound_journal_rejects_another_run(inputs):
    old = _mutate(inputs, "journal", lambda row: [
        record.update(attempt_id=venue._attempt_id("another-run", record["attempt_id"]))
        for record in row["rows"] if record["attempt_id"] is not None
    ])
    with pytest.raises(venue.VenueError, match="venue.witness.lifecycle"):
        venue.verify(old, pins=_pins(old))


def test_authentication_is_independent_of_canonical_bytes(inputs):
    forged = _mutate(inputs, "capture", lambda row: row.update(producer="other"))
    with pytest.raises(venue.VenueError, match="venue.authority.digest"):
        venue.verify(forged, pins=_pins(inputs))
    with pytest.raises(venue.VenueError, match="venue.binding.capture"):
        venue.verify(forged, pins=_pins(forged))


def _valid_exclusion(inputs):
    name = "observations"
    block = inputs[name].record()["blocks"][0]
    reference = block["slots"][0]["snapshots"][0]
    source = {**reference["source"], "line": reference["source"]["line"] + 10000}
    event = {
        **{key: reference[key] for key in ("clock", "boot", "clock_tick_ns", "time_ns_inode", "ns",
                                          "lease_id")},
        "rule": "foreign_activity", "block_id": block["block_id"], "observer": "independent-observer",
        "source": source,
    }
    observed = _mutate(inputs, name, lambda row: row["blocks"][0].update(exclusion_event=event))
    return _mutate(observed, "capture", lambda row: row["blocks"][0].update(
        exclusion={"rule": "foreign_activity", "source": source}))


def test_witnessed_exclusion_is_preserved_and_loses_aa_support(inputs):
    excluded = _valid_exclusion(inputs)
    receipt = venue.verify(excluded, pins=_pins(excluded)).record()
    assert receipt["status"] == "INSUFFICIENT"
    assert receipt["diagnoses"][0]["predicate"] == "venue.independence.aa_support"
    assert receipt["blocks"][0]["exclusion"]["rule"] == "foreign_activity"
    assert len(receipt["blocks"][0]["legs"]) == 4


def test_holdout_each_a_has_registered_clean_peers_and_never_b(tmp_path):
    inputs = _evidence(tmp_path, phase="confirmation")
    receipt = venue.verify(inputs, pins=_pins(inputs)).record()
    assert receipt["status"] == "FIXTURE"
    assert receipt["run_id"] == "run-venue-confirmation"
    holdout = [block for block in receipt["blocks"] if block["kind"] == "holdout"]
    assert len(holdout) == 16
    for block in holdout:
        for leg, sentinel in zip(block["legs"], block["sentinels"]):
            assert (leg["side"], leg["period"]) == (sentinel["side"], sentinel["period"])
            assert sentinel["exposure"] == "A"
            if leg["exposure"] == "A":
                assert leg["aa_references"]


def test_deadline_boundary_during_poll(inputs):
    registration = inputs["registration"].record()
    observed = inputs["observations"].record()
    block = next(row for row in registration["blocks"] if row["venue"] == "quiet")
    observation = _slot(observed, quiet=True)["snapshots"][0]
    lease = next(row for row in observed["leases"] if row["lease_id"] == block["lease_id"])
    before = {**observation, "ns": 199}
    lease = {**lease, "quiet_deadline_ns": 200}
    venue.check_checkpoint(block, before, lease, observed["binding"], registration["plan"])
    with pytest.raises(venue.VenueError, match="venue.deadline.quiet"):
        venue.check_checkpoint(block, {**before, "ns": 200}, lease, observed["binding"],
                               registration["plan"])


def test_linux_process_reads_current_affinity_and_birth():
    result = venue.observe_linux_process(os.getpid(), invocation="test-invocation", clock="test-monotonic")
    assert result["affinity"] == sorted(os.sched_getaffinity(0))
    assert set(result["affinity"]) <= set(result["effective_cpus"])
    assert result["process"]["pid"] == os.getpid()
    assert result["process"]["start_ticks"] > 0
    assert result["process"]["cgroup_inode"] > 0
    assert result["clock_tick_ns"] > 0


def test_interrupted_block_preserves_completed_prefix_and_missing_slots(inputs):
    capture = inputs["capture"].record()["blocks"][0]
    observed = inputs["observations"].record()["blocks"][0]
    first_missing = capture["slots"][2]["slot_id"]
    run_id = inputs["registration"].record()["plan"]["run_id"]
    missing_ids = {venue._attempt_id(run_id, item["slot_id"]) for item in capture["slots"][2:]}
    last_snapshot = observed["slots"][1]["snapshots"][-1]
    source = {**last_snapshot["source"], "line": last_snapshot["source"]["line"] + 10000}
    event = {
        **{key: last_snapshot[key] for key in ("clock", "boot", "clock_tick_ns", "time_ns_inode",
                                              "ns", "lease_id")},
        "rule": "acquisition_interrupted", "block_id": capture["block_id"],
        "first_missing_slot": first_missing, "observer": "independent-observer", "source": source,
    }
    observed_case = _mutate(inputs, "observations", lambda row: row["blocks"][0].update(
        exclusion_event=event, slots=observed["slots"][:2]))
    interrupted = _mutate(observed_case, "capture", lambda row: row["blocks"][0].update(
        slots=capture["slots"][:2], exclusion={"rule": "acquisition_interrupted", "source": source}))

    def remove_unstarted(row):
        row["rows"] = [record for record in row["rows"] if record["attempt_id"] not in missing_ids]
        for index, record in enumerate(row["rows"], 1):
            record["seq"] = index

    interrupted = _mutate(interrupted, "journal", remove_unstarted)
    result = venue.verify(interrupted, pins=_pins(interrupted)).record()
    assert result["status"] == "INSUFFICIENT"
    assert result["blocks"][0]["unobserved_slots"][0] == first_missing
    assert len(result["blocks"][0]["legs"]) == len(result["blocks"][0]["sentinels"]) == 1


def _fixture_store(where, inputs, contrast=None):
    where.mkdir(parents=True)
    selected = inputs
    if contrast == "forged-exclusion":
        selected = _mutate(inputs, "capture", lambda row: row["blocks"][0].update(
            exclusion={"rule": "foreign_activity"}))
    elif contrast == "recycled-pid":
        selected = _mutate(inputs, "observations", lambda row: _slot(row)["snapshots"][1]["process"].update(
            start_ticks=32768))
    elif contrast == "stale-lease":
        selected = _mutate(inputs, "observations", lambda row: row["leases"][0].update(expires_ns=1))
    elif contrast == "declared-contamination":
        selected = _mutate(inputs, "observations", lambda row: _slot(row)["history"].update(
            contamination_declared=True))
    elif contrast == "undeclared-contamination":
        selected = _mutate(inputs, "observations", lambda row: _slot(row, sentinel=True)["history"].update(
            b_ever=True))
    elif contrast == "witnessed-exclusion":
        selected = _valid_exclusion(inputs)
    for seal in selected.values():
        publish(where, seal)
    (where / "pins.json").write_text(json.dumps(_pins(selected), sort_keys=True, indent=2) + "\n")


def generate_fixtures(where):
    work = where / "fixture-work"
    work.mkdir(parents=True)
    inputs = _evidence(work)
    for case in (None, "forged-exclusion", "recycled-pid", "stale-lease", "declared-contamination",
                 "undeclared-contamination", "witnessed-exclusion"):
        _fixture_store(where / (case or "clean"), inputs, case)
    _fixture_store(where / "confirm", _evidence(work, phase="confirmation"))


@pytest.mark.parametrize(("field", "predicate"), [
    ("issued_ns", "venue.lease.stale_or_foreign"),
    ("quiet_start_ns", "venue.deadline.quiet"),
])
def test_witness_start_precedes_lease(inputs, field, predicate):
    first_poll = _slot(inputs["observations"].record(), quiet=True)["snapshots"][0]["ns"]

    def move_lease(record, opening):
        lease = next(row for row in record["leases"] if row["venue"] == "quiet")
        lease[field] = opening

    valid = _mutate(inputs, "observations", lambda row: move_lease(row, first_poll - 1))
    assert venue.verify(valid, pins=_pins(valid)).record()["status"] == "FIXTURE"
    early = _mutate(inputs, "observations", lambda row: move_lease(row, first_poll))
    with pytest.raises(venue.VenueError, match=predicate):
        venue.verify(early, pins=_pins(early))


def test_linux_process_reports_kernel_clock_kind():
    result = venue.observe_linux_process(os.getpid(), invocation="test-invocation", clock="opaque")
    assert result["clock"] == "opaque"
    assert result["clock_kind"] == "CLOCK_MONOTONIC"


@pytest.mark.parametrize("record_name", ["observations", "capture", "journal"])
def test_same_domain_label_cannot_mix_kernel_clocks(inputs, record_name):
    if record_name == "observations":
        change = lambda row: _slot(row)["snapshots"][1].update(clock_kind="CLOCK_MONOTONIC_RAW")
    elif record_name == "capture":
        binding = inputs["observations"].record()["binding"]
        change = lambda row: _slot(row)["calls"][0].update(
            clock_kind="CLOCK_MONOTONIC_RAW",
            **{key: binding[key] for key in ("boot", "time_ns_inode", "clock_tick_ns")},
        )
    else:
        change = lambda row: row.setdefault("clock_provenance", {}).update(clock_kind="CLOCK_MONOTONIC_RAW")
    altered = _mutate(inputs, record_name, change)
    assert venue.verify(inputs, pins=_pins(inputs)).record()["status"] == "FIXTURE"
    with pytest.raises(venue.VenueError, match=r"venue.clock.domain"):
        venue.verify(altered, pins=_pins(altered))


def _live_venue(inputs, tmp_path, *, custody=False, producer_override=None):
    records = {name: seal.record() for name, seal in inputs.items()}
    registration = records["registration"]
    plan = {**registration["plan"], "origin": "live", "clock_kind": "CLOCK_MONOTONIC"}
    blocks = [{key: value for key, value in row.items() if key not in {"legs", "order"}}
              for row in registration["blocks"]]
    incumbent, observed, capture = (records[key] for key in ("incumbent", "observations", "capture"))
    for record in (incumbent, observed, capture):
        record["origin"] = "live"
    provenance = {key: observed["binding"][key]
                  for key in ("boot", "clock", "time_ns_inode", "clock_tick_ns")}
    provenance["clock_kind"] = plan["clock_kind"]
    records["journal"]["clock_provenance"] = provenance
    observed["binding"].update(provenance)
    rows = {
        incumbent["producer"]: [("incumbent", "incumbent", incumbent)],
        observed["producer"]: [("binding", "owner", observed["binding"])],
        capture["producer"]: [],
    }
    for lease in observed["leases"]:
        lease["clock_kind"] = plan["clock_kind"]
        rows[observed["producer"]].append(("lease", lease["lease_id"], lease))
    for block in observed["blocks"]:
        for slot in block["slots"]:
            rows[observed["producer"]].append(("history", slot["slot_id"], slot["history"]))
            for snapshot in slot["snapshots"]:
                snapshot.update(provenance)
                rows[observed["producer"]].append(("snapshot", slot["slot_id"], snapshot))
    for block in capture["blocks"]:
        for slot in block["slots"]:
            for call in slot["calls"]:
                call.update(provenance)
                rows[capture["producer"]].append(("call", slot["slot_id"], call))

    archive = None
    if custody:
        policies = {
            producer: ExportPolicy(tmp_path / f"{producer}.jsonl",
                                   (producer_override or producer) if producer == observed["producer"] else producer,
                                   venue.SOURCE_ROW, {"schema": str, "assertion_sha256": str},
                                   ("assertion_sha256",))
            for producer in rows
        }
        archive = Archive(tmp_path / "archive", policies, max_cut_bytes=1_000_000, disk_reserve_bytes=1)
        for producer, assertions in rows.items():
            items = [venue.source_row(*assertion) for assertion in assertions]
            policies[producer].path.write_text("".join(json.dumps(item) + "\n" for item in items))
            published = archive.publish_cut(producer, "venue", mandatory=True)
            entries = archive.read_cut(published["cut_id"])["rows"]
            for (_, _, assertion), entry in zip(assertions, entries, strict=True):
                coordinate = entry["coordinate"]
                assertion["source"] = {key: coordinate[key] for key in ("cut_id", "digest", "line")}

    sealed_incumbent = venue._seal(venue.INCUMBENT, incumbent)
    registered = venue.register(plan, blocks, guards=inputs["guards"], incumbent=sealed_incumbent)
    for record in (observed, capture):
        record["registration_sha256"] = registered.digest
    return {**inputs, "registration": registered, "incumbent": sealed_incumbent,
            "observations": venue._seal(venue.OBSERVATIONS, observed),
            "capture": venue._seal(venue.CAPTURE, capture),
            "journal": venue._seal(venue.JOURNAL, records["journal"])}, archive


def test_live_venue_requires_source_archive(inputs, tmp_path):
    live, _ = _live_venue(inputs, tmp_path)
    orphan = _mutate(live, "observations", lambda row:
                     _slot(row)["snapshots"][1]["source"].update(line=10000))
    with pytest.raises(venue.VenueError, match=r"venue.authority.archive"):
        venue.verify(orphan, pins=_pins(orphan))


def test_live_venue_reopens_pinned_source_rows(inputs, tmp_path, capsys):
    live, archive = _live_venue(inputs, tmp_path, custody=True)
    pins = _pins(live)
    receipt = venue.verify(live, pins=pins, archive=archive)
    assert receipt.record()["status"] == "READY"
    assert venue.verify_receipt(receipt, live, pins=pins, archive=archive) == receipt
    store, pin_file = tmp_path / "seals", tmp_path / "pins.json"
    store.mkdir()
    for seal in live.values():
        publish(store, seal)
    pin_file.write_text(json.dumps(pins))
    cli = [str(store), str(pin_file), "--archive", str(archive.root),
           "--max-cut-bytes", "1000000", "--disk-reserve-bytes", "1"]
    assert venue.main(cli) == venue.main([*cli, "--replay", receipt.digest]) == 0
    assert [json.loads(line) for line in capsys.readouterr().out.splitlines()] == [
        {"receipt_sha256": receipt.digest, "status": "READY"},
        {"receipt_sha256": receipt.digest, "status": "READY"},
    ]

    def snapshot(row):
        return _slot(row)["snapshots"][1]

    for field, value, predicate in (("boot", "other-boot", "venue.ownership.boot"),
                                    ("time_ns_inode", 99, "venue.clock.domain")):
        shifted = _mutate(live, "capture", lambda row: _slot(row)["calls"][0].update({field: value}))
        with pytest.raises(venue.VenueError, match=predicate):
            venue.verify(shifted, pins=_pins(shifted), archive=archive)

    for change in (lambda row: snapshot(row)["source"].update(line=10000),
                   lambda row: snapshot(row)["counters"].update(competing_cpu_ns=7)):
        altered = _mutate(live, "observations", change)
        with pytest.raises(venue.VenueError, match=r"venue.authority.digest"):
            venue.verify(altered, pins=pins, archive=archive)
        with pytest.raises(venue.VenueError, match=r"venue.authority.source_row"):
            venue.verify(altered, pins=_pins(altered), archive=archive)

    wrong_dir = tmp_path / "wrong-producer"
    wrong_dir.mkdir()
    wrong_producer, wrong_archive = _live_venue(inputs, wrong_dir, custody=True,
                                              producer_override="wrong-producer")
    with pytest.raises(venue.VenueError, match=r"venue.authority.source_cut"):
        venue.verify(wrong_producer, pins=_pins(wrong_producer), archive=wrong_archive)


if __name__ == "__main__":
    import sys

    generate_fixtures(Path(sys.argv[1]))


def c1_queue_inputs(fault=None, *, size=9):
    capacity, resume = 8, 100
    offers, rows, enqueue, dequeue = [], [], [], []
    incumbent = {"incumbent-lease": 8192}
    for i in range(size):
        occurrence, reservation = f"offer-{i + 1}", f"reservation-{i + 1}"
        offers.append({"occurrence": occurrence, "offered_ns": 10 + i, "reserved_bytes": 4096,
                       "reservation": reservation, "artifact_sha256": digest("registered artifact")})
        if i >= capacity:
            rows.append({"occurrence": occurrence, "receipt_ns": 30, "disposition": "queue_full",
                         "reservation_events": []})
            continue
        enqueue.append({"occurrence": occurrence, "tick_ns": 10 + i, "depth": i + 1})
        dequeued = resume + 10 * i
        dequeue.append({"occurrence": occurrence, "tick_ns": dequeued, "depth": min(size, capacity) - i - 1})
        total = 16 * 1024 * 1024
        floor = total // 4 + 512 * 1024
        events = [{"stage": stage, "reservation": reservation, "bytes": 4096, "tick_ns": dequeued + j}
                  for j, stage in enumerate(("reserve", "native_start", "post_create_recheck",
                                             "native_gone", "refund"), 1)]
        rows.append({"occurrence": occurrence, "receipt_ns": dequeued + 6, "disposition": "verified",
                     "native_artifact_sha256": digest("registered artifact"), "memtotal_kib": total,
                     "pre_available_kib": floor, "post_available_kib": floor, "reservation_events": events})
    spec = {"queue_id": "paused-catalogue", "offers": offers, "capacity": capacity, "resume_ns": resume,
            "clock": "fixture-clock", "incumbents": incumbent}
    evidence = {"receipts": rows, "enqueue": enqueue, "dequeue": dequeue, "clock": "fixture-clock",
                "incumbents_after": dict(incumbent)}
    if fault == "dropped-refusal":
        rows.pop()
    elif fault == "fifo":
        dequeue[0]["occurrence"], dequeue[1]["occurrence"] = dequeue[1]["occurrence"], dequeue[0]["occurrence"]
    elif fault == "artifact":
        rows[0]["native_artifact_sha256"] = digest("foreign artifact")
    elif fault == "pre":
        rows[0]["pre_available_kib"] -= 1
        rows[0].update(disposition="pre_create_ram_refusal", reservation_events=[])
    elif fault == "post":
        rows[0]["post_available_kib"] -= 1
        rows[0]["disposition"] = "post_create_ram_refusal"
    elif fault == "incumbent":
        evidence["incumbents_after"]["incumbent-lease"] += 1
    elif fault == "late-receipt":
        from engine.lifecycle.stages import C1_OPERATION_NS
        rows[0]["receipt_ns"] = offers[0]["offered_ns"] + C1_OPERATION_NS + 1
    elif fault == "late-overflow":
        rows[-1]["receipt_ns"] = resume
    elif fault == "post-no-refund":
        rows[0]["post_available_kib"] -= 1
        rows[0]["disposition"] = "post_create_ram_refusal"
        rows[0]["reservation_events"].pop()
    return spec, evidence


def test_c1_paused_queue_accounts_ninth_refusal_and_resumes_fifo():
    result = venue.replay_c1_queue(*c1_queue_inputs())
    assert result["issues"] == () and result["refusals"] == ("offer-9",)
    assert (result["offered"], result["admitted"]) == (9, 8)
    assert list(result["dispositions"].values()) == ["verified"] * 8 + ["queue_full"]
    healthy = venue.replay_c1_queue(*c1_queue_inputs(size=8))
    assert healthy["issues"] == healthy["refusals"] == ()


@pytest.mark.parametrize(("fault", "subject", "reason"), [
    ("dropped-refusal", "offer-9", "missing_queue_disposition"),
    ("fifo", "offer-1", "invalid_fifo_dequeue"),
    ("artifact", "offer-1", "expected_wrong_artifact"),
    ("post-no-refund", "reservation-1", "invalid_reservation_trace"),
    ("incumbent", "incumbent-lease", "incumbent_charge_changed"),
    ("late-receipt", "offer-1", "queue_disposition_outside_horizon"),
    ("late-overflow", "offer-9", "late_overflow_refusal"),
])
def test_c1_queue_faults_name_affected_occurrence_or_reservation(fault, subject, reason):
    assert (subject, reason) in venue.replay_c1_queue(*c1_queue_inputs(fault))["issues"]


@pytest.mark.parametrize(("fault", "disposition"), [
    ("pre", "pre_create_ram_refusal"), ("post", "post_create_ram_refusal"),
])
def test_c1_ram_limit_one_kib_below_has_accounted_refusal(fault, disposition):
    result = venue.replay_c1_queue(*c1_queue_inputs(fault))
    assert result["issues"] == () and result["dispositions"]["offer-1"] == disposition


def c1_retirement_inputs(fault=None):
    kinds = ("process", "fd", "mapping", "socket", "mount", "unlinked_inode", "dev_shm", "lease", "reservation")
    spec = {"occurrence": "stop-offer", "endpoint": "retirement", "clock": "fixture-clock", "stop_ns": 10,
            "objects": [{"id": f"{kind}-a", "kind": kind, "generation": "boot-a:42:7"} for kind in kinds]}
    rows = [dict(row, present_before_stop=True, closed_ns=20 + index)
            for index, row in enumerate(spec["objects"])]
    spec["objects"][-1]["reserved_bytes"] = 4096
    rows[-1]["released_bytes"] = 4096
    if fault in kinds:
        for row in rows:
            if row["kind"] == fault:
                row["closed_ns"] = 5_000_000_011 if fault == "reservation" else None
    if fault == "unproved-pre-stop":
        rows[0]["present_before_stop"] = False
    elif fault == "early":
        rows[-1]["closed_ns"] = 20
    elif fault == "foreign-refund":
        rows[-1]["released_bytes"] = 4095
    provided = list(kinds)
    if fault == "no-shm-coverage":
        provided.remove("dev_shm")
    return spec, {"clock": spec["clock"], "objects": rows, "coverage": provided}


@pytest.mark.parametrize(("fault", "subject", "reason"), [
    ("process", "process-a", "retained_process"), ("fd", "fd-a", "retained_fd"),
    ("mapping", "mapping-a", "retained_mapping"),
    ("reservation", "reservation-a", "late_reservation_release"),
    ("early", "reservation-a", "released_before_owners_closed"),
    ("foreign-refund", "reservation-a", "reservation_refund_mismatch"),
    ("no-shm-coverage", "stop-offer", "census_coverage_missing:dev_shm"),
    ("unproved-pre-stop", "process-a", "pre_stop_ownership_unverified"),
])
def test_c1_retirement_requires_complete_census_and_timely_refund(fault, subject, reason):
    assert venue.replay_c1_retirement(*c1_retirement_inputs()) == {
        "issues": (), "settled": True, "stop_to_retirement_ns": 18, "registered_charge_bytes": 4096,
    }
    result = venue.replay_c1_retirement(*c1_retirement_inputs(fault))
    assert (subject, reason) in result["issues"]
    assert not result["settled"] and result["stop_to_retirement_ns"] is None


def c1_census_inputs(control, fault=None):
    from engine.safety.venue import C1_CADENCE_NS

    clock = "fixture-clock"
    generations = ["boot-a:42:7", "boot-a:43:8"]
    assigned, cycles = [], []
    for index in range(44):
        start = index * 6_000_000_000
        ticks = [start + n * C1_CADENCE_NS for n in range(51)]
        deadline = ticks[-1]
        identity = f"cycle-{index + 1}"
        slot = {"id": identity, "peak_ticks_ns": ticks, "drain_deadline_ns": deadline,
                "phase": "warmup" if index < 24 else "measured"}
        assigned.append(slot)
        growth = max(0, index - 23) * 1_048_576 if control == "plant" or fault == "pss-leak" else 0
        if fault == "sub-threshold":
            growth = max(0, index - 23) * (venue.C1_SENSITIVITY_BYTES_PER_CYCLE - 1)

        def sample(tick, pending):
            return {"tick_ns": tick, "shmem_bytes": 512, "scope_peak_bytes": 4_000_000 + growth,
                    "processes": [{"generation": generations[0], "tick_ns": tick,
                                   "pss_bytes": 1000 + pending, "rss_anon_bytes": 500 + pending},
                                  {"generation": generations[1], "tick_ns": tick,
                                   "pss_bytes": 2000, "rss_anon_bytes": 1000}]}

        peaks = [sample(tick, growth + 1_048_576) for tick in ticks]
        settled = sample(deadline + 1, growth)
        if fault == "shmem-leak":
            settled["shmem_bytes"] += max(0, index - 23) * 1_048_576
        cycles.append({"id": identity, "clock": clock, "peaks": peaks, "settled": settled})
    if fault == "witness":
        cycles[-1]["settled"]["processes"].pop()
    elif fault == "sample":
        cycles[-1]["peaks"].pop(2)
    elif fault == "shmem":
        cycles[-1]["settled"]["shmem_bytes"] = None
    elif fault == "skew":
        cycles[-1]["settled"]["processes"][0]["tick_ns"] += 11
    elif fault == "late-settled":
        settled = cycles[-1]["settled"]
        settled["tick_ns"] = assigned[-1]["drain_deadline_ns"] + C1_CADENCE_NS + 1
        for process in settled["processes"]:
            process["tick_ns"] = settled["tick_ns"]
    return {"endpoint": "census", "control": control, "block": f"block-{control}", "clock": clock,
            "generations": generations, "cycles": assigned, "max_skew_ns": 10}, {"cycles": cycles}


def test_c1_r_plant_distinguishes_post_drain_retention_from_freed_sham():
    plant = venue.replay_c1_census(*c1_census_inputs("plant"))
    sham = venue.replay_c1_census(*c1_census_inputs("sham"))
    assert not plant["issues"] and not sham["issues"]
    assert plant["measured_cycles"] == sham["measured_cycles"] == 20
    assert plant["pss_slope"] == plant["rss_anon_slope"] == 1_048_576
    assert plant["pss_slope"] >= venue.C1_SENSITIVITY_BYTES_PER_CYCLE
    assert sham["pss_slope"] == sham["rss_anon_slope"] == plant["shmem_slope"] == 0
    assert sham["pss_peak_bytes"] > 1_048_576 and sham["scope_peak_bytes"] > 0


@pytest.mark.parametrize(("fault", "reason"), [
    ("witness", "incomplete_or_duplicate_process_census"), ("sample", "census_phase_or_cadence_mismatch"),
    ("shmem", "missing_or_unsynchronized_census_metric"), ("skew", "missing_or_unsynchronized_census_metric"),
    ("late-settled", "census_phase_or_cadence_mismatch"),
])
def test_c1_r_missing_support_withholds_slope(fault, reason):
    result = venue.replay_c1_census(*c1_census_inputs("plant", fault))
    assert result["issues"] == (("cycle-44", reason),) and result["pss_slope"] is None


def test_c1_queue_cannot_reuse_an_incumbent_reservation():
    spec, evidence = c1_queue_inputs()
    spec["offers"][0]["reservation"] = "incumbent-lease"
    with pytest.raises(ValueError, match="incumbent-lease:queue_reservation_belongs_to_incumbent"):
        venue.replay_c1_queue(spec, evidence)


@pytest.mark.parametrize("fault", ["both-late", "late-refund", "late-episode"])
def test_c1_verified_queue_reservations_cannot_outlive_drain(fault):
    from engine.lifecycle.stages import C1_DRAIN_NS, C1_OPERATION_NS

    spec, evidence = c1_queue_inputs(size=8)
    gone, refund = evidence["receipts"][0]["reservation_events"][-2:]
    if fault == "both-late":
        gone["tick_ns"] = refund["tick_ns"] = 10**15
    elif fault == "late-refund":
        refund["tick_ns"] = gone["tick_ns"] + C1_DRAIN_NS + 1
    else:
        refund["tick_ns"] = evidence["dequeue"][0]["tick_ns"] + C1_OPERATION_NS + C1_DRAIN_NS + 1
        gone["tick_ns"] = refund["tick_ns"] - C1_DRAIN_NS
    replay = venue.replay_c1_queue(spec, evidence)
    assert ("reservation-1", "invalid_reservation_trace") in replay["issues"]
    assert replay["dispositions"]["offer-1"] == "outcome_unknown" and replay["latencies"] == ()


@pytest.mark.parametrize(("phase", "refund_ns", "reason"), [
    ("pre", 500, "expected_pre_create_ram_refusal"),
    ("post", 500, "expected_post_create_ram_refusal"),
    ("refunded", 111, None),
])
def test_c1_queue_uses_outstanding_reservations_at_each_ram_check(phase, refund_ns, reason):
    spec, evidence = c1_queue_inputs(size=2)
    first, second = evidence["receipts"]
    first["reservation_events"][-2]["tick_ns"] = refund_ns - 1
    first["reservation_events"][-1]["tick_ns"] = refund_ns
    if phase == "post":
        second["pre_available_kib"] += 512 * 1024
    replay = venue.replay_c1_queue(spec, evidence)
    if reason is None:
        assert replay["issues"] == () and replay["dispositions"]["offer-2"] == "verified"
    else:
        assert ("offer-2", reason) in replay["issues"]
        assert replay["dispositions"]["offer-2"] == "outcome_unknown"


@pytest.mark.parametrize("lane", ["enqueue", "dequeue"])
def test_c1_fifo_rejects_non_integer_previous_tick(lane):
    spec, evidence = c1_queue_inputs(size=2)
    evidence[lane][0]["tick_ns"] = None
    replay = venue.replay_c1_queue(spec, evidence)
    for occurrence in ("offer-1", "offer-2"):
        assert (occurrence, f"invalid_fifo_{lane}") in replay["issues"]
    assert replay["latencies"] == ()


@pytest.mark.parametrize(("fault", "affected"), [
    ("later-offer", "offer-1"),
    ("late-receipt", "offer-2"),
    ("wrong-disposition", "offer-2"),
    ("foreign-debit", "offer-2"),
])
def test_c1_queue_headroom_counts_structural_spans(fault, affected):
    spec, evidence = c1_queue_inputs(fault, size=2)
    first, second = evidence["receipts"]
    if fault == "later-offer":
        evidence["dequeue"][1]["tick_ns"] = 105
        first["receipt_ns"], second["receipt_ns"] = 125, 110
        for event, tick in zip(first["reservation_events"], range(120, 125)):
            event["tick_ns"] = tick
        for event, tick in zip(second["reservation_events"], (106, 107, 108, 125, 130)):
            event["tick_ns"] = tick
    else:
        first["reservation_events"][-2]["tick_ns"] = 499
        first["reservation_events"][-1]["tick_ns"] = 500
        if fault == "wrong-disposition":
            first["disposition"] = "pre_create_ram_refusal"
        elif fault == "foreign-debit":
            first["reservation_events"][0]["reservation"] = "unregistered-lease"

    replay = venue.replay_c1_queue(spec, evidence)
    if fault == "foreign-debit":
        assert replay["issues"] == (("reservation-1", "invalid_reservation_trace"),)
        assert replay["dispositions"][affected] == "verified"
        return
    assert (affected, "expected_pre_create_ram_refusal") in replay["issues"]
    assert replay["dispositions"][affected] == "outcome_unknown"
    assert replay["latencies"] == ()
    if fault == "later-offer":
        assert replay["dispositions"]["offer-2"] == "verified"
    else:
        assert replay["dispositions"]["offer-1"] == "outcome_unknown"


@pytest.mark.parametrize(("fault", "subject", "reason"), [
    ("missing-enqueues", "offer-1", "invalid_fifo_enqueue"),
    ("fifo", "offer-2", "invalid_fifo_dequeue"),
    ("enqueued-overflow", "offer-9", "invalid_fifo_enqueue"),
    ("foreign-clock", "paused-catalogue", "queue_clock_mismatch"),
    ("incumbent", "incumbent-lease", "incumbent_charge_changed"),
    ("enqueue-at-resume", "offer-2", "invalid_fifo_enqueue"),
    ("dequeue-before-resume", "offer-1", "invalid_fifo_dequeue"),
    ("enqueue-before-offer", "offer-1", "invalid_fifo_enqueue"),
    ("unassigned-receipt", "unknown-offer", "unassigned_queue_receipt"),
    ("early-receipt", "offer-1", "disposition_before_dequeue"),
    ("reserve-before-dequeue", "reservation-1", "invalid_reservation_trace"),
    ("recheck-after-receipt", "reservation-1", "invalid_reservation_trace"),
    ("refund-after-refusal", "reservation-1", "invalid_reservation_trace"),
])
def test_c1_queue_guards_withhold_affected_credit(fault, subject, reason):
    size = 9 if fault in ("enqueued-overflow", "foreign-clock", "incumbent") else 2
    spec, evidence = c1_queue_inputs("post" if fault == "refund-after-refusal" else fault, size=size)
    first = evidence["receipts"][0]
    if fault == "missing-enqueues":
        evidence["enqueue"].clear()
    elif fault == "enqueued-overflow":
        evidence["enqueue"].append({"occurrence": "offer-9", "tick_ns": 18, "depth": 9})
    elif fault == "foreign-clock":
        evidence["clock"] = "foreign-clock"
    elif fault == "enqueue-at-resume":
        evidence["enqueue"][-1]["tick_ns"] = spec["resume_ns"]
    elif fault == "dequeue-before-resume":
        evidence["dequeue"][0]["tick_ns"] = spec["resume_ns"] - 1
    elif fault == "enqueue-before-offer":
        evidence["enqueue"][0]["tick_ns"] -= 1
    elif fault == "unassigned-receipt":
        evidence["receipts"].append(dict(first, occurrence=subject))
    elif fault == "early-receipt":
        # A pre-create refusal has no reservation trace that could reject it separately.
        first.update(disposition="pre_create_ram_refusal", pre_available_kib=0,
                     reservation_events=[], receipt_ns=spec["resume_ns"] - 1)
    elif fault == "reserve-before-dequeue":
        first["reservation_events"][0]["tick_ns"] = spec["resume_ns"] - 1
    elif fault in ("recheck-after-receipt", "refund-after-refusal"):
        first["receipt_ns"] -= 4 if fault == "recheck-after-receipt" else 2

    result = venue.replay_c1_queue(spec, evidence)
    assert (subject, reason) in result["issues"] and result["latencies"] == ()
    if fault in ("missing-enqueues", "foreign-clock", "incumbent"):
        assert set(result["dispositions"].values()) == {"outcome_unknown"} and result["refusals"] == ()
    elif fault != "unassigned-receipt":
        assert result["dispositions"][subject.replace("reservation-", "offer-")] == "outcome_unknown"
        assert result["refusals"] == ()


def test_c1_ram_floor_caps_host_fraction_at_twenty_gib():
    spec, evidence = c1_queue_inputs(size=1)
    boundary = 20 * 1024 * 1024 + 512 * 1024
    first = evidence["receipts"][0]
    first.update(memtotal_kib=96 * 1024 * 1024, pre_available_kib=boundary, post_available_kib=boundary)
    replay = venue.replay_c1_queue(spec, evidence)
    assert replay["issues"] == () and replay["dispositions"]["offer-1"] == "verified"


@pytest.mark.parametrize("fault", ["missing-refund", "invalid-refund", "missing-final-refund"])
def test_c1_queue_bad_refund_does_not_remove_active_debit(fault):
    post = fault == "missing-final-refund"
    spec, evidence = c1_queue_inputs(None if post else "post-no-refund", size=2)
    first, second = evidence["receipts"]
    if post:
        first["reservation_events"][-2]["tick_ns"] = 199
        first["reservation_events"][-1]["tick_ns"] = 200
        first["receipt_ns"] = 201
        second["pre_available_kib"] += 512 * 1024
        second["reservation_events"].pop()
    elif fault == "invalid-refund":
        first["reservation_events"].append(dict(first["reservation_events"][-1], stage="refund", bytes=0))
    reason = "expected_post_create_ram_refusal" if post else "expected_pre_create_ram_refusal"
    replay = venue.replay_c1_queue(spec, evidence)
    assert ("offer-2", reason) in replay["issues"]
    assert replay["dispositions"]["offer-2"] == "outcome_unknown"


@pytest.mark.parametrize("memtotal", [None, 0, False])
def test_c1_queue_missing_memtotal_is_localized(memtotal):
    spec, evidence = c1_queue_inputs(size=1)
    evidence["receipts"][0]["memtotal_kib"] = memtotal
    result = venue.replay_c1_queue(spec, evidence)
    assert ("offer-1", "missing_memtotal_ram") in result["issues"]
    assert result["dispositions"] == {"offer-1": "outcome_unknown"}


@pytest.mark.parametrize(("fault", "subject", "reason"), [
    ("extra", "cycle-45", "unassigned_census_cycle"),
    ("missing", "cycle-44", "missing_census_cycle"),
    ("clock", "cycle-44", "census_phase_or_cadence_mismatch"),
])
def test_c1_census_rejects_wrong_cycle_coverage(fault, subject, reason):
    spec, evidence = c1_census_inputs("plant")
    if fault == "extra":
        evidence["cycles"].append(dict(evidence["cycles"][-1], id=subject))
    elif fault == "missing":
        evidence["cycles"].pop()
    else:
        evidence["cycles"][-1]["clock"] = "foreign-clock"
    replay = venue.replay_c1_census(spec, evidence)
    assert (subject, reason) in replay["issues"] and replay["pss_slope"] is None
