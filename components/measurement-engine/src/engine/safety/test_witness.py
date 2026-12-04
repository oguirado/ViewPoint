from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import sqlite3
from threading import Event, get_ident

import pytest

from engine.safety.witness import (
    AdmissionClosed,
    EvidenceRejected,
    PersistenceError,
    RAM_FLOOR_BYTES,
    Witness,
)


OWNER = "front-owner"
OBSERVER = "drain-observer"
ATTEMPT = "attempt-a"
PROCESS = "owned-process-generation-3"
DOMAIN = "fixture-monotonic"
CHARGE = 1024**3
MAX_AGE = 10


@pytest.fixture
def rig(tmp_path):
    ticks = [100]
    spool = tmp_path / "safety.sqlite3"

    def open_witness(**overrides):
        options = {
            "owner": OWNER, "observer": OBSERVER, "clock_domain": DOMAIN,
            "clock_ns": lambda: ticks[0], "max_capacity_age_ns": MAX_AGE,
        }
        return Witness(spool, **(options | overrides))

    return open_witness, spool, ticks


def allow(witness, tick, *, available=RAM_FLOOR_BYTES + 2 * CHARGE):
    witness.grant_clearance(OWNER, custody_intact=True)
    witness.observe_capacity(OWNER, available_bytes=available, observed_ns=tick)


def reserve(witness, attempt_id=ATTEMPT):
    witness.reserve(
        OWNER, attempt_id, process_identity=PROCESS, generation=3, reserved_bytes=CHARGE,
    )


def proof(tick, **overrides):
    return {
        "process_identity": PROCESS, "generation": 3, "clock_domain": DOMAIN,
        "observed_ns": tick, "process_retired": True, "leases_released": True,
        "resources_settled": True,
    } | overrides


def kinds(witness):
    return [row["kind"] for row in witness.journal()]


def test_replay_owner_start_stop_drain_and_durable_close(rig):
    open_witness, _, ticks = rig
    starts = []
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        ticks[0] += 1
        witness.dispatch(OWNER, ATTEMPT, lambda: starts.append(ticks[0]))
        ticks[0] += 2
        witness.stop(OWNER, reason="PARADA", trigger_ns=ticks[0] - 1)
        assert witness.admission_reason == "PARADA"
        assert witness.held_bytes == CHARGE
        ticks[0] += 3
        witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0]))
        assert witness.held_bytes == CHARGE
        ticks[0] += 4
        witness.close_attempt(OWNER, ATTEMPT)
        witness.close_attempt(OWNER, ATTEMPT)
        assert witness.held_bytes == 0
        events = witness.journal()

    assert [row["kind"] for row in events] == [
        "binding", "reserved", "dispatch_intent", "attempt_started", "stop", "drained",
        "terminal",
    ]
    start, stop, drain, terminal = events[3:]
    assert starts == [start["observed_ns"]]
    assert stop["trigger_ns"] < stop["admission_closed_ns"] < drain["observed_ns"]
    assert drain["observer"] == OBSERVER
    assert drain["observed_ns"] == terminal["drain_ns"] < terminal["observed_ns"]
    assert terminal["released_bytes"] == CHARGE
    with open_witness() as recovered:
        assert recovered.journal() == events
        assert recovered.admission_reason == "PARADA"
        assert recovered.held_bytes == 0


def test_stop_beats_dispatch_paused_before_start(rig, monkeypatch):
    open_witness, _, ticks = rig
    intent_waiting, stop_latched, release_intent = Event(), Event(), Event()
    starts = []
    with open_witness() as witness, ThreadPoolExecutor(max_workers=2) as pool:
        allow(witness, ticks[0])
        reserve(witness)
        record = witness._record
        latch = witness._latch_stop

        def wait_before_intent(kind, *args, **details):
            if kind == "dispatch_intent":
                intent_waiting.set()
                assert release_intent.wait(5)
            return record(kind, *args, **details)

        def signal_latch(*args, **details):
            latch(*args, **details)
            stop_latched.set()

        monkeypatch.setattr(witness, "_record", wait_before_intent)
        monkeypatch.setattr(witness, "_latch_stop", signal_latch)
        dispatch = pool.submit(witness.dispatch, OWNER, ATTEMPT, lambda: starts.append(ATTEMPT))
        try:
            assert intent_waiting.wait(5)
            intent_ns = ticks[0]
            ticks[0] += 1
            stop = pool.submit(witness.stop, OWNER, reason="PARADA", trigger_ns=ticks[0])
            assert stop_latched.wait(5)
            ticks[0] += 1
        finally:
            release_intent.set()
        stop.result(timeout=5)
        with pytest.raises(AdmissionClosed, match="PARADA"):
            dispatch.result(timeout=5)
        with pytest.raises(AdmissionClosed, match="PARADA"):
            reserve(witness, "later-attempt")
        assert starts == []
        assert kinds(witness) == ["binding", "reserved", "dispatch_intent", "stop", "refused", "refused"]
        intent, stop_row = witness.journal()[2:4]
        assert intent["observed_ns"] == intent_ns < stop_row["admission_closed_ns"]
        assert witness.held_bytes == CHARGE
        witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0]))
        witness.close_attempt(OWNER, ATTEMPT)
        assert witness.held_bytes == 0
        assert witness.admission_reason == "PARADA"


@pytest.mark.parametrize("invalidate", ["missing", "stale", "future"])
def test_dispatch_rechecks_capacity_evidence(rig, invalidate):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        if invalidate == "missing":
            witness.observe_capacity(OWNER, available_bytes=None, observed_ns=None)
            reason = "missing_capacity"
        elif invalidate == "future":
            witness.observe_capacity(
                OWNER, available_bytes=RAM_FLOOR_BYTES + CHARGE, observed_ns=ticks[0] + 1,
            )
            reason = "missing_capacity"
        else:
            ticks[0] += MAX_AGE + 1
            reason = "stale_capacity"
        with pytest.raises(AdmissionClosed, match=reason):
            witness.dispatch(OWNER, ATTEMPT, lambda: pytest.fail("start without fresh capacity"))
        with pytest.raises(AdmissionClosed, match=reason):
            reserve(witness, "another-attempt")
        assert witness.held_bytes == CHARGE
        assert [row["phase"] for row in witness.journal() if row["kind"] == "refused"] == [
            "dispatch", "reserve",
        ]


def test_capacity_can_expire_during_intent_persistence(rig, monkeypatch):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        record = witness._record

        def advance_during_intent(kind, *args, **details):
            record(kind, *args, **details)
            if kind == "dispatch_intent":
                ticks[0] += MAX_AGE + 1

        monkeypatch.setattr(witness, "_record", advance_during_intent)
        with pytest.raises(AdmissionClosed, match="stale_capacity"):
            witness.dispatch(OWNER, ATTEMPT, lambda: pytest.fail("start after capacity expiry"))
        assert "attempt_started" not in kinds(witness)
        assert witness.held_bytes == CHARGE


def test_floor_accounts_for_outstanding_reservations_and_latches_on_breach(rig):
    open_witness, _, ticks = rig
    assert RAM_FLOOR_BYTES == 20 * 1024**3
    with open_witness() as witness:
        witness.observe_capacity(
            OWNER, available_bytes=RAM_FLOOR_BYTES + CHARGE, observed_ns=ticks[0],
        )
        with pytest.raises(AdmissionClosed, match="missing_clearance_or_custody"):
            reserve(witness)
        witness.grant_clearance(OWNER, custody_intact=True)
        reserve(witness)
        with pytest.raises(AdmissionClosed, match="insufficient_headroom"):
            reserve(witness, "extra")
        ticks[0] += 1
        witness.observe_capacity(
            OWNER, available_bytes=RAM_FLOOR_BYTES - 1, observed_ns=ticks[0],
        )
        ticks[0] += 1
        allow(witness, ticks[0])
        assert witness.admission_reason == "RAM_FLOOR"
        assert witness.held_bytes == CHARGE
        stop = witness.journal()[-1]
        assert stop["available_bytes"] == RAM_FLOOR_BYTES - 1


def test_forbidden_field_closes_admission_and_never_reaches_spool(rig):
    open_witness, spool, ticks = rig
    marker = "SYNTHETIC-EXCLUDED-SECRET-94c3ff"
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        entry = proof(ticks[0], raw_argv={"value": marker})
        with pytest.raises(EvidenceRejected, match="unclassified field"):
            witness.observe_drain(OBSERVER, ATTEMPT, entry)
        assert witness.admission_reason == "FORBIDDEN_EVIDENCE"
        assert witness.held_bytes == CHARGE
        with pytest.raises(EvidenceRejected, match="settlement"):
            witness.close_attempt(OWNER, ATTEMPT)
        assert kinds(witness)[-2:] == ["stop", "evidence_rejected"]
        assert marker not in repr(witness.journal())
        for file in spool.parent.glob("safety.sqlite3*"):
            assert marker.encode() not in file.read_bytes()
            assert b"raw_argv" not in file.read_bytes()


@pytest.mark.parametrize("mismatch", [
    {"process_identity": "foreign-process"}, {"generation": 2}, {"process_retired": False},
    {"leases_released": None}, {"resources_settled": False}, {"clock_domain": "other-domain"},
    {"observed_ns": 99},
])
def test_unproven_owned_settlement_keeps_charge(rig, mismatch):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        witness.dispatch(OWNER, ATTEMPT, lambda: None)
        witness.stop(OWNER, reason="PARADA", trigger_ns=ticks[0])
        with pytest.raises(EvidenceRejected, match="unverified"):
            witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0]) | mismatch)
        with pytest.raises(EvidenceRejected, match="settlement"):
            witness.close_attempt(OWNER, ATTEMPT)
        assert witness.held_bytes == CHARGE
        assert kinds(witness)[-1] == "stop"


def test_only_bound_owner_and_independent_observer_can_attest(rig):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        with pytest.raises(PermissionError, match="owner"):
            witness.dispatch(OBSERVER, ATTEMPT, lambda: pytest.fail("foreign dispatch"))
        with pytest.raises(PermissionError, match="owner"):
            witness.stop(OBSERVER, reason="PARADA", trigger_ns=ticks[0])
        with pytest.raises(PermissionError, match="observer"):
            witness.observe_drain(OWNER, ATTEMPT, proof(ticks[0]))
        assert kinds(witness) == ["binding", "reserved"]
        assert witness.held_bytes == CHARGE


def test_terminal_transaction_interruption_keeps_charge_through_restart(rig):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        witness.dispatch(OWNER, ATTEMPT, lambda: None)
        witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0]))
        # Reject the terminal at the durable boundary. The temporary trigger
        # vanishes at close so the original terminal intent can be retried.
        witness._db.execute(
            "CREATE TEMP TRIGGER interrupt_terminal AFTER INSERT ON events "
            "WHEN NEW.event_key = 'terminal:attempt-a' "
            "BEGIN SELECT RAISE(ABORT, 'injected terminal interruption'); END"
        )
        with pytest.raises(PersistenceError, match="mandatory evidence"):
            witness.close_attempt(OWNER, ATTEMPT)
        assert witness.held_bytes == CHARGE
        assert "terminal" not in kinds(witness)
        assert witness.admission_reason == "DATA_LOSS"
        with pytest.raises(AdmissionClosed, match="DATA_LOSS"):
            reserve(witness, "blocked")
    with open_witness() as recovered:
        allow(recovered, ticks[0])
        assert recovered.admission_reason == "DATA_LOSS"
        assert recovered.held_bytes == CHARGE
        recovered.close_attempt(OWNER, ATTEMPT)
        recovered.close_attempt(OWNER, ATTEMPT)
        assert kinds(recovered).count("terminal") == 1
        assert recovered.held_bytes == 0
        assert recovered.admission_reason == "DATA_LOSS"


def test_terminal_acknowledgement_interruption_reuses_durable_coordinate(rig, monkeypatch):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        witness.dispatch(OWNER, ATTEMPT, lambda: None)
        witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0]))
        apply = witness._apply

        def interrupt_ack(row):
            if row["kind"] == "terminal":
                raise KeyboardInterrupt
            apply(row)

        with monkeypatch.context() as injection:
            injection.setattr(witness, "_apply", interrupt_ack)
            with pytest.raises(KeyboardInterrupt):
                witness.close_attempt(OWNER, ATTEMPT)
        durable = next(row for row in witness.journal() if row["kind"] == "terminal")
        assert witness.admission_reason == "DATA_LOSS"
        assert witness.held_bytes == CHARGE
        ticks[0] += 1
        witness.close_attempt(OWNER, ATTEMPT)
        terminals = [row for row in witness.journal() if row["kind"] == "terminal"]
        assert terminals == [durable]
        assert witness.held_bytes == 0


def test_reopen_unsettled_spool_has_one_writer_and_stays_closed(rig):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        witness.dispatch(OWNER, ATTEMPT, lambda: None)
        with pytest.raises(BlockingIOError):
            open_witness()
    with pytest.raises(EvidenceRejected, match="different owner"):
        open_witness(owner="new-owner")
    with open_witness() as recovered:
        allow(recovered, ticks[0])
        assert recovered.admission_reason == "WITNESS_RECOVERY"
        assert recovered.held_bytes == CHARGE
        recovered.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0]))
        recovered.close_attempt(OWNER, ATTEMPT)
        assert recovered.held_bytes == 0
        assert kinds(recovered)[-3:] == ["stop", "drained", "terminal"]


def test_stale_low_capacity_latches_and_retains_minimum(rig):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        witness.grant_clearance(OWNER, custody_intact=True)
        witness.observe_capacity(
            OWNER, available_bytes=RAM_FLOOR_BYTES + CHARGE, observed_ns=ticks[0] - MAX_AGE - 3,
        )
        assert witness.admission_reason == "stale_capacity"
        assert "stop" not in kinds(witness)
        low = RAM_FLOOR_BYTES - CHARGE
        witness.observe_capacity(OWNER, available_bytes=low, observed_ns=ticks[0] - MAX_AGE - 1)
        allow(witness, ticks[0])
        assert witness.admission_reason == "RAM_FLOOR"
        assert witness.journal()[-1]["min_available_bytes"] == low
        assert witness.summarize()["min_available_bytes"] == low
    with open_witness() as witness:
        assert witness.admission_reason == "RAM_FLOOR"
        assert witness.summarize()["min_available_bytes"] == low


def test_stop_observation_precedes_gate_closure_and_later_breaches_persist(rig):
    open_witness, _, ticks = rig
    started, stop_observed, release_start = Event(), Event(), Event()
    stop_thread = []

    def clock():
        tick = ticks[0]
        if stop_thread == [get_ident()]:
            stop_observed.set()
        return tick

    def start():
        started.set()
        assert release_start.wait(5)

    def stop(witness):
        stop_thread.append(get_ident())
        witness.stop(OWNER, reason="PARADA", trigger_ns=99)

    with open_witness(clock_ns=clock) as witness, ThreadPoolExecutor(max_workers=2) as pool:
        allow(witness, ticks[0])
        reserve(witness)
        dispatch = pool.submit(witness.dispatch, OWNER, ATTEMPT, start)
        try:
            assert started.wait(5)
            stopping = pool.submit(stop, witness)
            assert stop_observed.wait(5)
            ticks[0] += 5
        finally:
            release_start.set()
        stopping.result(timeout=5)
        dispatch.result(timeout=5)
        witness.grant_clearance(OWNER, custody_intact=False)
        witness.grant_clearance(OWNER, custody_intact=False)
        ticks[0] += 2
        witness.observe_capacity(OWNER, available_bytes=RAM_FLOOR_BYTES - 1, observed_ns=ticks[0])
        witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0]))
        witness.close_attempt(OWNER, ATTEMPT)
        summary = witness.summarize()
        assert witness.admission_reason == "PARADA"
        assert summary["starts_after_stop"] == 0
        assert [s["reason"] for s in summary["stops"]] == ["PARADA", "DATA_LOSS", "RAM_FLOOR"]
        assert summary["stops"][0]["stop_to_admission_close_ns"] == 5
        assert summary["stops"][0]["trigger_to_admission_close_ns"] == 6
        assert summary["stops"][0]["stop_to_drain_ns"] == 2
        assert summary["terminal_coverage"]["terminal"] == 1
    with open_witness() as witness:
        assert witness.summarize() == summary


def test_reboot_retains_charge_and_marks_cross_epoch_drain_incomparable(rig):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        witness.dispatch(OWNER, ATTEMPT, lambda: None)
        witness.stop(OWNER, reason="PARADA", trigger_ns=ticks[0])
    ticks[0] = 2
    with pytest.raises(EvidenceRejected, match="future"):
        open_witness()
    with open_witness(clock_domain="next-boot") as witness:
        assert witness.held_bytes == CHARGE
        assert witness.admission_reason == "PARADA"
        assert witness.summarize()["terminal_coverage"]["missing_attempts"] == [ATTEMPT]
        assert [row["kind"] for row in witness.journal()][-2:] == [
            "clock_epoch_changed", "stop_observed",
        ]
        assert witness.summarize()["stops"][-1]["reason"] == "WITNESS_RECOVERY"
        with pytest.raises(EvidenceRejected, match="settlement"):
            witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0]))
        witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0], clock_domain="next-boot"))
        assert witness.held_bytes == CHARGE
        witness.close_attempt(OWNER, ATTEMPT)
        assert witness.held_bytes == 0
        prior, recovery = witness.summarize()["stops"]
        assert prior["stop_to_drain_ns"] is None and prior["drain_clock_incomparable"]
        assert recovery["stop_to_drain_ns"] == 0 and not recovery["drain_clock_incomparable"]
        rows = witness.journal()
    with open_witness(clock_domain="next-boot") as witness:
        assert witness.journal() == rows
        assert witness.held_bytes == 0
    with pytest.raises(EvidenceRejected, match="retired clock epoch"):
        open_witness()


def test_reboot_after_drain_recovers_original_owned_settlement(rig):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0]))
    ticks[0] = 1
    with open_witness(clock_domain="next-boot") as witness:
        assert witness.admission_reason == "WITNESS_RECOVERY"
        assert witness.held_bytes == CHARGE
        witness.close_attempt(OWNER, ATTEMPT)
        terminal = witness.journal()[-1]
        assert terminal["drain_clock_domain"] == DOMAIN
        assert terminal["clock_domain"] == "next-boot"
    with open_witness(clock_domain="next-boot") as witness:
        assert witness.held_bytes == 0


def test_upgrade_preserves_legacy_journal_coordinates(rig):
    open_witness, spool, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        witness.dispatch(OWNER, ATTEMPT, lambda: None)
        witness.stop(OWNER, reason="PARADA", trigger_ns=ticks[0])
        witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0]))
        witness.close_attempt(OWNER, ATTEMPT)
        rows = witness.journal()
    # The previous producer stored a clock domain on the binding only.
    with sqlite3.connect(spool) as database:
        for row in rows:
            seq = row.pop("seq")
            for key in ("recorded_ns", "min_available_bytes", "drain_clock_domain"):
                row.pop(key, None)
            if row["kind"] != "binding":
                row.pop("clock_domain")
            database.execute("UPDATE events SET body = ? WHERE seq = ?", (json.dumps(row), seq))
            row["seq"] = seq
    with open_witness() as witness:
        assert witness.journal() == rows
        assert witness.admission_reason == "PARADA"
        assert witness.held_bytes == 0
        assert witness.summarize()["terminal_coverage"]["terminal"] == 1
        _, events = witness.export_work_events(producer="legacy-spool", ingested_at_utc=1000)
        assert events[-1].as_dict()["clock_source"] == DOMAIN


def test_only_reflected_started_charge_can_discount_headroom(rig):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        ticks[0] += 1
        available = RAM_FLOOR_BYTES + CHARGE
        witness.observe_capacity(
            OWNER, available_bytes=available, observed_ns=ticks[0],
            accounted_bytes={ATTEMPT: 4 * CHARGE, "unknown-attempt": CHARGE},
        )
        with pytest.raises(AdmissionClosed, match="insufficient_headroom"):
            reserve(witness, "second-attempt")
        witness.dispatch(OWNER, ATTEMPT, lambda: None)
        with pytest.raises(AdmissionClosed, match="insufficient_headroom"):
            reserve(witness, "second-attempt")
        ticks[0] += 1
        witness.observe_capacity(
            OWNER, available_bytes=available, observed_ns=ticks[0],
            accounted_bytes={ATTEMPT: CHARGE - 1},
        )
        with pytest.raises(AdmissionClosed, match="insufficient_headroom"):
            reserve(witness, "second-attempt")
        ticks[0] += 1
        witness.observe_capacity(
            OWNER, available_bytes=available, observed_ns=ticks[0],
            accounted_bytes={ATTEMPT: 4 * CHARGE},
        )
        reserve(witness, "second-attempt")
        assert witness.held_bytes == 2 * CHARGE
        with pytest.raises(AdmissionClosed, match="insufficient_headroom"):
            reserve(witness, "third-attempt")


def test_safe_settlement_and_lease_reclaim_export_as_closed_work_cut(rig):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        ticks[0] += 5
        lease = {
            "lease_id": "lease-a", "process_identity": PROCESS, "clock_domain": DOMAIN,
            "expires_ns": 101, "observed_ns": ticks[0], "waiter_cpu_ns": 0,
        }
        with pytest.raises(EvidenceRejected, match="owner retirement"):
            witness.observe_lease_reclaim(OBSERVER, ATTEMPT, **lease, owner_alive=True, live_generation=3)
        assert "lease_reclaimed" not in kinds(witness)
        witness.observe_lease_reclaim(
            OBSERVER, ATTEMPT, **lease, owner_alive=False, live_generation=None, owner_death_ns=102,
        )
        witness.observe_lease_reclaim(
            OBSERVER, ATTEMPT, **(lease | {"lease_id": "lease-b"}), owner_alive=True, live_generation=4,
        )
        assert witness.held_bytes == CHARGE
        witness.observe_drain(
            OBSERVER, ATTEMPT, proof(ticks[0], peak_charged_bytes=CHARGE, allocator_peak_bytes=0),
        )
        witness.close_attempt(OWNER, ATTEMPT)
        assert [r["owner_death_to_reclaim_ns"] for r in witness.summarize()["lease_reclaims"]] == [3, None]
        cut, events = witness.export_work_events(producer="owner-spool", ingested_at_utc=1000)
        rows = [json.loads(line) for line in cut.splitlines()]
        assert witness.journal() == rows
        assert rows[-2]["peak_charged_bytes"] == CHARGE
        assert rows[-2]["allocator_peak_bytes"] == 0
        assert len(events) == len(rows)
        for line, event in enumerate(events, 1):
            envelope = event.as_dict()
            assert event.exact and envelope["schema"] == "work.event.v1"
            assert envelope["source_digest"] == sha256(cut).hexdigest()
            assert envelope["source_line"] == line
            assert envelope["observed_at_utc"] is None
        assert events[-1].as_dict()["kind"] == "attempt_finished"
    with open_witness() as witness:
        assert witness.export_work_events(producer="owner-spool", ingested_at_utc=1000) == (cut, events)


@pytest.mark.parametrize("source", ["drain", "lease"])
def test_noninteger_diagnostics_are_excluded_from_durable_bytes(rig, source):
    open_witness, spool, ticks = rig
    bad_value = "fixture-exclusive-unclassified-value"
    with open_witness() as witness:
        allow(witness, ticks[0])
        reserve(witness)
        with pytest.raises(EvidenceRejected, match="unclassified|numeric"):
            if source == "drain":
                witness.observe_drain(OBSERVER, ATTEMPT, proof(ticks[0], swap_bytes=bad_value))
            else:
                witness.observe_lease_reclaim(
                    OBSERVER, ATTEMPT, lease_id="lease-a", process_identity=PROCESS,
                    clock_domain=DOMAIN, expires_ns=ticks[0], observed_ns=ticks[0],
                    owner_alive=False, live_generation=None, waiter_cpu_ns=bad_value,
                )
        assert witness.admission_reason == "FORBIDDEN_EVIDENCE"
        assert witness.held_bytes == CHARGE
        for path in spool.parent.glob("safety.sqlite3*"):
            assert bad_value.encode() not in path.read_bytes()


def test_full_sync_wal_and_combined_write_ahead_dispatch(rig):
    open_witness, _, ticks = rig
    with open_witness() as witness:
        allow(witness, ticks[0])
        assert witness._db.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert witness._db.execute("PRAGMA synchronous").fetchone() == (2,)
        statements = []
        witness._db.set_trace_callback(statements.append)

        def start():
            durable = witness._db.execute("SELECT body FROM events").fetchall()
            assert [json.loads(body)["kind"] for body, in durable] == [
                "binding", "reserved", "dispatch_intent",
            ]
            assert statements.count("COMMIT") == 1

        witness.reserve_and_dispatch(
            OWNER, ATTEMPT, start, process_identity=PROCESS, generation=3, reserved_bytes=CHARGE,
        )
        assert statements.count("COMMIT") == 2
        assert kinds(witness)[-1] == "attempt_started"


def test_combined_dispatch_does_not_start_or_leave_partial_reservation_on_write_error(rig):
    open_witness, _, ticks = rig
    started = []
    with open_witness() as witness:
        allow(witness, ticks[0])
        witness._db.execute(
            "CREATE TEMP TRIGGER interrupt_intent AFTER INSERT ON events "
            "WHEN NEW.body LIKE '%\"kind\": \"dispatch_intent\"%' "
            "BEGIN SELECT RAISE(ABORT, 'injected intent interruption'); END"
        )
        with pytest.raises(PersistenceError, match="mandatory evidence"):
            witness.reserve_and_dispatch(
                OWNER, ATTEMPT, lambda: started.append(True),
                process_identity=PROCESS, generation=3, reserved_bytes=CHARGE,
            )
        assert started == []
        assert kinds(witness) == ["binding", "stop"]
        assert witness.admission_reason == "DATA_LOSS"
        assert witness.held_bytes == 0
