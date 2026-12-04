"""Durable, replayable state for one owner and one independent drain observer.

The caller authenticates both actors and supplies opaque work identities, safe
capacity snapshots and a monotonic clock in a named domain. The owner retains
control of actual dispatch and teardown. A stop latches for the spool lifetime.
Use a dedicated spool on trusted storage, separate from optional capture.
"""

from collections.abc import Callable, Mapping
from collections import Counter
from dataclasses import dataclass
import fcntl
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
from threading import Lock, RLock

from engine.contract.events import make_event


RAM_FLOOR_BYTES = 20 * 1024**3
SCHEMA = "viewpoint.safety.witness.v1"
_OPAQUE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}")
_STOP_REASONS = {"PARADA", "RAM_FLOOR", "FORBIDDEN_EVIDENCE", "DATA_LOSS"}
_SETTLEMENT_FLAGS = ("process_retired", "leases_released", "resources_settled")
_DRAIN_FIELDS = frozenset(
    ("process_identity", "generation", "clock_domain", "observed_ns", *_SETTLEMENT_FLAGS)
)
_DRAIN_METRICS = frozenset(
    ("peak_charged_bytes", "cgroup_peak_bytes", "allocator_peak_bytes", "psi_stall_ns", "swap_bytes")
)
_STOP_KINDS = {"stop", "stop_observed"}
_INTERNAL_STOPS = {"DISPATCH_UNCERTAIN", "WITNESS_RECOVERY"}


class AdmissionClosed(RuntimeError):
    """The attached reason is suitable for a work-only receipt."""


class EvidenceRejected(ValueError):
    """A transition lacks matching owned evidence."""


class PersistenceError(RuntimeError):
    """Mandatory evidence could not be confirmed durable."""


def _opaque(value):
    return type(value) is str and _OPAQUE_ID.fullmatch(value) is not None


def _nonnegative_int(value):
    return type(value) is int and value >= 0


@dataclass
class _Attempt:
    process_identity: str
    generation: int
    reserved_bytes: int
    reserved_ns: int
    clock_domain: str
    dispatch_ns: int | None = None
    started: bool = False
    drain_ns: int | None = None
    drain_domain: str | None = None
    drain_metrics: dict | None = None
    closed: bool = False


class Witness:
    """Single-writer witness. Use a context manager and a boot-specific clock domain."""

    def __init__(
        self,
        spool: Path,
        *,
        owner: str,
        observer: str,
        clock_domain: str,
        clock_ns: Callable[[], int],
        max_capacity_age_ns: int,
    ):
        if not all(map(_opaque, (owner, observer, clock_domain))) or owner == observer:
            raise ValueError("distinct owner and observer identities and a clock domain are required")
        if not _nonnegative_int(max_capacity_age_ns) or max_capacity_age_ns == 0:
            raise ValueError("a positive capacity age limit is required")
        self._binding = {
            "schema": SCHEMA,
            "owner": owner,
            "observer": observer,
            "clock_domain": clock_domain,
            "max_capacity_age_ns": max_capacity_age_ns,
            "ram_floor_bytes": RAM_FLOOR_BYTES,
        }
        self._clock = clock_ns
        self._lock = Lock()
        # Keep persistence outside this gate so a stop can interrupt a slow intent write.
        self._gate = RLock()
        self._stop = None
        self._stops = {}
        self._persisted_stops = set()
        self._cleared = False
        self._capacity = None
        self._latest_capacity = None
        self._min_available_bytes = None
        self._attempts = {}
        self._held_bytes = 0
        spool = Path(spool).resolve()
        self._writer = spool.with_name(spool.name + ".lock").open("ab")
        self._db = None
        try:
            fcntl.flock(self._writer, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._db = sqlite3.connect(spool, check_same_thread=False)
            (journal_mode,) = self._db.execute("PRAGMA journal_mode=WAL").fetchone()
            if journal_mode != "wal":
                raise PersistenceError("witness requires a durable WAL")
            self._db.execute("PRAGMA synchronous=FULL")
            self._db.execute("PRAGMA journal_size_limit=4194304")
            self._db.execute(
                "CREATE TABLE IF NOT EXISTS events ("
                "seq INTEGER PRIMARY KEY, event_key TEXT UNIQUE, body TEXT NOT NULL)"
            )
            self._restore()
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self.close()

    def close(self):
        """Release the writer handle. Outstanding charges remain in the spool."""
        with self._lock:
            if self._db is not None:
                self._db.close()
                self._db = None
            self._writer.close()

    def journal(self):
        """Return independent copies in durable sequence order."""
        with self._lock:
            return self._rows()

    def export_work_events(self, *, producer: str, ingested_at_utc: int):
        """Return closed native JSONL bytes and their contract events.

        Use a spool-specific producer identity. Monotonic coordinates stay in
        the native rows, and the exported bytes supply the source digest.
        """
        if not _opaque(producer):
            raise EvidenceRejected("an opaque spool producer identity is required")
        rows = self.journal()
        cut = b"".join(
            (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
            for row in rows
        )
        digest = sha256(cut).hexdigest()
        events = []
        kinds = {
            "reserved": "queued", "dispatch_intent": "dispatched",
            "attempt_started": "attempt_started", "terminal": "attempt_finished",
        }
        for line, row in enumerate(rows, 1):
            fields = {
                name: row[name] for name in ("reason", "phase") if name in row
            }
            fields["clock_source"] = row.get("clock_domain", rows[0]["clock_domain"])
            events.append(make_event(
                kind=kinds.get(row["kind"], "tool_observed"), producer=producer,
                producer_version="1", native_schema=SCHEMA, native_key=row["seq"],
                native_row=row, closed=True, attribution_grade="exact",
                source_digest=digest, source_line=line, ingested_at_utc=ingested_at_utc,
                fields=fields, field_origins=dict.fromkeys(fields, {"grade": "observed"}),
            ))
        return cut, tuple(events)

    def summarize(self):
        """Reduce the durable journal to safety, settlement and lease diagnostics."""
        rows = self.journal()
        by_kind = {}
        for row in rows:
            if "clock_domain" not in row:
                row["clock_domain"] = rows[0]["clock_domain"]
            by_kind.setdefault(row["kind"], []).append(row)
        reserved = by_kind.get("reserved", [])
        drains = {r["attempt_id"]: r for r in by_kind.get("drained", [])}
        terminals = {r["attempt_id"]: r for r in by_kind.get("terminal", [])}
        stops = sorted(
            by_kind.get("stop", []) + by_kind.get("stop_observed", []), key=lambda row: row["seq"],
        )
        refusals = Counter(row["reason"] for row in by_kind.get("refused", []))
        starts = by_kind.get("attempt_started", [])
        minima = [
            row.get("min_available_bytes", row.get("available_bytes"))
            for row in rows
        ]
        return {
            "starts_after_stop": sum(
                row["seq"] > stops[0]["seq"] or (
                    row["clock_domain"] == stops[0]["clock_domain"]
                    and row["observed_ns"] > stops[0]["admission_closed_ns"]
                )
                for row in starts
            ) if stops else 0,
            "refusal_counts": dict(refusals),
            "terminal_coverage": {
                "reserved": len(reserved), "terminal": len(terminals),
                "missing_attempts": [
                    row["attempt_id"] for row in reserved if row["attempt_id"] not in terminals
                ],
            },
            "min_available_bytes": min((n for n in minima if n is not None), default=None),
            "stops": [self._summarize_stop(stop, reserved, drains, terminals) for stop in stops],
            "lease_reclaims": [
                {**row, "owner_death_to_reclaim_ns": (
                    row["observed_ns"] - row["owner_death_ns"]
                    if row["owner_death_ns"] is not None else None
                )}
                for row in by_kind.get("lease_reclaimed", [])
            ],
        }

    @staticmethod
    def _summarize_stop(stop, reserved, drains, terminals):
        closed_ns = stop["admission_closed_ns"]
        domain = stop["clock_domain"]
        outstanding = [
            row["attempt_id"] for row in reserved
            if row["seq"] < stop["seq"] and (
                row["attempt_id"] not in terminals
                or terminals[row["attempt_id"]]["seq"] > stop["seq"]
                or terminals[row["attempt_id"]]["clock_domain"] == domain
                and terminals[row["attempt_id"]]["observed_ns"] > closed_ns
            )
        ]
        drain_delays = [
            max(0, drains[key]["observed_ns"] - closed_ns)
            for key in outstanding if key in drains and drains[key]["clock_domain"] == domain
        ]
        return {
            "seq": stop["seq"], "reason": stop["reason"], "clock_domain": domain,
            "trigger_to_admission_close_ns": closed_ns - stop["trigger_ns"],
            "stop_to_admission_close_ns": closed_ns - stop["observed_ns"],
            "stop_to_drain_ns": (
                max(drain_delays, default=None) if len(drain_delays) == len(outstanding) else None
            ),
            "drain_clock_incomparable": any(
                key in drains and drains[key]["clock_domain"] != domain for key in outstanding
            ),
        }

    @property
    def held_bytes(self):
        with self._lock:
            return self._held_bytes

    @property
    def admission_reason(self):
        """Return the reason admission is closed, or None if the gate is open."""
        with self._lock, self._gate:
            return self._admission_reason(self._clock())

    def grant_clearance(self, actor: str, *, custody_intact: bool | None):
        self._require_actor(actor, "owner")
        if custody_intact is False:
            self._latch_stop("DATA_LOSS")
            with self._lock:
                self._flush_stop()
        else:
            with self._gate:
                self._cleared = custody_intact is True and self._stop is None

    def observe_capacity(
        self, actor: str, *, available_bytes: int | None, observed_ns: int | None,
        accounted_bytes: Mapping[str, int] | None = None,
    ):
        """Accept owner-attested charges already reflected in this MemAvailable sample."""
        self._require_actor(actor, "owner")
        received_ns = self._clock()
        accounted = dict(accounted_bytes) if isinstance(accounted_bytes, Mapping) else {}
        accounting_valid = (
            (accounted_bytes is None or isinstance(accounted_bytes, Mapping))
            and all(_opaque(key) and _nonnegative_int(value) for key, value in accounted.items())
        )
        with self._gate:
            snapshot = (observed_ns, available_bytes, accounted)
            if not (
                _nonnegative_int(available_bytes)
                and _nonnegative_int(observed_ns)
                and observed_ns <= received_ns
            ):
                self._capacity = None
                return
            if self._latest_capacity is not None:
                previous_ns, previous_bytes, _ = self._latest_capacity
                if observed_ns < previous_ns or (
                    observed_ns == previous_ns and available_bytes != previous_bytes
                ):
                    self._capacity = None
                    return
                if observed_ns == previous_ns and snapshot != self._capacity:
                    accounting_valid = False
            self._latest_capacity = snapshot
            self._capacity = snapshot if accounting_valid else None
            self._retain_minimum(available_bytes)
            low = available_bytes < RAM_FLOOR_BYTES
            if low:
                self._latch_stop(
                    "RAM_FLOOR", observed_ns, observed_ns=received_ns, available_bytes=available_bytes,
                )
        if low:
            with self._lock:
                self._flush_stop()

    def reserve(
        self, actor: str, attempt_id: str, *, process_identity: str,
        generation: int, reserved_bytes: int,
    ):
        self._reserve(actor, attempt_id, process_identity, generation, reserved_bytes, start=None)

    def reserve_and_dispatch(
        self, actor: str, attempt_id: str, start: Callable[[], None], *,
        process_identity: str, generation: int, reserved_bytes: int,
    ):
        """Persist the reservation and write-ahead intent together for immediate starts."""
        if not callable(start):
            raise EvidenceRejected("an owner start callback is required")
        self._reserve(actor, attempt_id, process_identity, generation, reserved_bytes, start=start)

    def _reserve(self, actor, attempt_id, process_identity, generation, reserved_bytes, *, start):
        self._require_actor(actor, "owner")
        if not (
            _opaque(attempt_id) and _opaque(process_identity)
            and _nonnegative_int(generation) and _nonnegative_int(reserved_bytes)
        ):
            raise EvidenceRejected("reservation requires an opaque identity and a known charge")
        with self._lock:
            if attempt_id in self._attempts:
                raise EvidenceRejected("attempt identity is already reserved")
            with self._gate:
                now = self._clock()
                reason = self._admission_reason(now, reserved_bytes)
                capacity = self._capacity
                minimum = self._min_available_bytes
            if reason is not None:
                self._refuse(attempt_id, "reserve", reason)
            capacity_ns, available_bytes, _ = capacity
            reservation = dict(
                observed_ns=now, process_identity=process_identity,
                generation=generation, reserved_bytes=reserved_bytes,
                capacity_ns=capacity_ns, available_bytes=available_bytes, min_available_bytes=minimum,
            )
            if start is None:
                self._record("reserved", attempt_id, **reservation)
            else:
                self._persist((
                    self._row("reserved", attempt_id, **reservation),
                    self._row("dispatch_intent", attempt_id, observed_ns=now),
                ))
                self._start(attempt_id, start)

    def dispatch(self, actor: str, attempt_id: str, start: Callable[[], None]):
        """Release a bounded owner start callback under the stop gate.

        The callback must synchronously release the start and return without
        calling back into the witness. An exception leaves the outcome uncertain.
        """
        self._require_actor(actor, "owner")
        if not callable(start):
            raise EvidenceRejected("an owner start callback is required")
        with self._lock:
            attempt = self._attempt(attempt_id)
            if attempt.dispatch_ns is not None or attempt.drain_ns is not None:
                raise EvidenceRejected("attempt has already left the reservation stage")
            with self._gate:
                intent_ns = self._clock()
                reason = self._admission_reason(intent_ns)
            if reason is not None:
                self._refuse(attempt_id, "dispatch", reason)
            self._record("dispatch_intent", attempt_id, observed_ns=intent_ns)
            self._start(attempt_id, start)

    def _start(self, attempt_id, start):
        try:
            with self._gate:
                start_ns = self._clock()
                reason = self._admission_reason(start_ns)
                if reason is None:
                    start()
        except BaseException:
            self._latch_stop("DISPATCH_UNCERTAIN", start_ns)
            self._flush_stop()
            raise
        if reason is not None:
            self._refuse(attempt_id, "dispatch", reason)
        self._record("attempt_started", attempt_id, observed_ns=start_ns)

    def stop(self, actor: str, *, reason: str, trigger_ns: int):
        self._require_actor(actor, "owner")
        observed_ns = self._clock()
        if (
            type(reason) is not str or reason not in _STOP_REASONS
            or not _nonnegative_int(trigger_ns) or trigger_ns > observed_ns
        ):
            raise EvidenceRejected("stop requires a known trigger and monotonic coordinate")
        self._latch_stop(reason, trigger_ns, observed_ns=observed_ns)
        with self._lock:
            self._flush_stop()

    def observe_drain(self, actor: str, attempt_id: str, proof: Mapping):
        """Require an independent process, lease and resource settlement witness."""
        self._require_actor(actor, "observer")
        with self._lock:
            if not isinstance(proof, Mapping):
                raise EvidenceRejected("drain requires structured evidence")
            proof = dict(proof)
            fields = proof.keys()
            metrics = {key: proof[key] for key in fields & _DRAIN_METRICS}
            if fields - _DRAIN_FIELDS - _DRAIN_METRICS or not all(
                map(_nonnegative_int, metrics.values())
            ):
                self._reject_forbidden("drain contains an unclassified field or value")
            if not _DRAIN_FIELDS <= fields:
                raise EvidenceRejected("drain evidence is incomplete")
            attempt = self._attempt(attempt_id)
            observed_ns = proof["observed_ns"]
            earliest_ns = (
                attempt.dispatch_ns if attempt.dispatch_ns is not None else attempt.reserved_ns
            )
            if not (
                _nonnegative_int(observed_ns) and observed_ns <= self._clock()
                and (attempt.clock_domain != self._binding["clock_domain"] or earliest_ns <= observed_ns)
                and type(proof["clock_domain"]) is str
                and proof["clock_domain"] == self._binding["clock_domain"]
                and type(proof["process_identity"]) is str
                and proof["process_identity"] == attempt.process_identity
                and _nonnegative_int(proof["generation"])
                and proof["generation"] == attempt.generation
                and all(proof[flag] is True for flag in _SETTLEMENT_FLAGS)
            ):
                raise EvidenceRejected("ownership, ordering or settlement is unverified")
            if attempt.drain_ns is not None:
                if (observed_ns, proof["clock_domain"], metrics) != (
                    attempt.drain_ns, attempt.drain_domain, attempt.drain_metrics,
                ):
                    raise EvidenceRejected("drain evidence conflicts with its durable observation")
                return
            self._flush_stop()
            self._record(
                "drained", attempt_id, observed_ns=observed_ns,
                process_identity=attempt.process_identity, generation=attempt.generation,
                observer=actor, **dict.fromkeys(_SETTLEMENT_FLAGS, True), **metrics,
            )

    def observe_lease_reclaim(
        self, actor: str, attempt_id: str, *, lease_id: str, process_identity: str,
        clock_domain: str, expires_ns: int, observed_ns: int, owner_alive: bool,
        live_generation: int | None, owner_death_ns: int | None = None,
        waiter_cpu_ns: int | None = None,
    ):
        """Attest an expired lease whose bound owner died or whose identity was reused."""
        self._require_actor(actor, "observer")
        with self._lock:
            attempt = self._attempt(attempt_id)
            if not (
                _opaque(lease_id) and type(process_identity) is str
                and process_identity == attempt.process_identity
                and type(clock_domain) is str and clock_domain == self._binding["clock_domain"]
                and _nonnegative_int(expires_ns) and _nonnegative_int(observed_ns)
                and expires_ns <= observed_ns <= self._clock()
                and (attempt.clock_domain != clock_domain or expires_ns >= attempt.reserved_ns)
                and (
                    owner_alive is False and live_generation is None
                    or owner_alive is True and _nonnegative_int(live_generation)
                    and live_generation != attempt.generation
                )
            ):
                raise EvidenceRejected("lease expiry and owner retirement or reuse require proof")
            if (
                owner_death_ns is not None and not (
                    owner_alive is False and _nonnegative_int(owner_death_ns)
                    and owner_death_ns <= observed_ns
                    and (attempt.clock_domain != clock_domain or owner_death_ns >= attempt.reserved_ns)
                )
                or waiter_cpu_ns is not None and not _nonnegative_int(waiter_cpu_ns)
            ):
                self._reject_forbidden("invalid numeric lease reclaim evidence")
            self._flush_stop()
            self._record(
                "lease_reclaimed", attempt_id, observed_ns=observed_ns, observer=actor,
                lease_id=lease_id, process_identity=process_identity, generation=attempt.generation,
                expires_ns=expires_ns, owner_alive=owner_alive, live_generation=live_generation,
                owner_death_ns=owner_death_ns, waiter_cpu_ns=waiter_cpu_ns,
            )

    def close_attempt(self, actor: str, attempt_id: str):
        """Release a charge only after independent drain and durable close."""
        self._require_actor(actor, "owner")
        with self._lock:
            attempt = self._attempt(attempt_id)
            if attempt.drain_ns is None:
                raise EvidenceRejected("verified owned settlement is required before close")
            if attempt.closed:
                return
            self._flush_stop()
            with self._gate:
                minimum = self._min_available_bytes
            self._record(
                "terminal", attempt_id, released_bytes=attempt.reserved_bytes,
                generation=attempt.generation, drain_ns=attempt.drain_ns,
                drain_clock_domain=attempt.drain_domain, min_available_bytes=minimum,
            )

    def _reject_forbidden(self, message):
        self._latch_stop("FORBIDDEN_EVIDENCE")
        self._flush_stop()
        self._record("evidence_rejected", reason="FORBIDDEN_EVIDENCE")
        raise EvidenceRejected(message)

    def _require_actor(self, actor, role):
        if type(actor) is not str or actor != self._binding[role]:
            raise PermissionError(f"authenticated {role} is required")

    def _attempt(self, attempt_id):
        if not _opaque(attempt_id) or attempt_id not in self._attempts:
            raise EvidenceRejected("no owned reservation for the attempt")
        return self._attempts[attempt_id]

    def _admission_reason(self, now, additional_bytes=0):
        if self._db is None:
            return "witness_closed"
        if self._stop is not None:
            return self._stop["reason"]
        if not self._cleared:
            return "missing_clearance_or_custody"
        if self._capacity is None:
            return "missing_capacity"
        observed_ns, available_bytes, accounted_bytes = self._capacity
        if not 0 <= now - observed_ns <= self._binding["max_capacity_age_ns"]:
            return "stale_capacity"
        reflected = 0
        for attempt_id, amount in accounted_bytes.items():
            attempt = self._attempts.get(attempt_id)
            if (
                attempt is not None and attempt.started and not attempt.closed
                and attempt.clock_domain == self._binding["clock_domain"]
                and attempt.dispatch_ns < observed_ns
                and (attempt.drain_ns is None or (
                    attempt.drain_domain == attempt.clock_domain and observed_ns < attempt.drain_ns
                ))
            ):
                reflected += min(amount, attempt.reserved_bytes)
        if available_bytes - (self._held_bytes - reflected) - additional_bytes < RAM_FLOOR_BYTES:
            return "insufficient_headroom"
        return None

    def _refuse(self, attempt_id, phase, reason):
        self._flush_stop()
        self._record("refused", attempt_id, phase=phase, reason=reason)
        raise AdmissionClosed(reason)

    def _retain_minimum(self, available_bytes):
        if available_bytes is not None and (
            self._min_available_bytes is None or available_bytes < self._min_available_bytes
        ):
            self._min_available_bytes = available_bytes

    def _latch_stop(self, reason, trigger_ns=None, *, observed_ns=None, **details):
        if observed_ns is None:
            observed_ns = self._clock()
        with self._gate:
            domain = self._binding["clock_domain"]
            key = (domain, reason)
            if key in self._stops:
                return
            stop = {
                "reason": reason, "trigger_ns": observed_ns if trigger_ns is None else trigger_ns,
                "observed_ns": observed_ns, "admission_closed_ns": self._clock(),
                "clock_domain": domain, "min_available_bytes": self._min_available_bytes, **details,
            }
            if self._stop is None:
                self._stop = stop
                self._cleared = False
            self._stops[key] = stop

    def _flush_stop(self):
        while True:
            with self._gate:
                pending = next(
                    (stop for key, stop in self._stops.items() if key not in self._persisted_stops),
                    None,
                )
            if pending is None:
                return
            self._record("stop" if pending is self._stop else "stop_observed", **pending)

    def _rows(self):
        return [
            {"seq": seq, **json.loads(body)}
            for seq, body in self._db.execute("SELECT seq, body FROM events ORDER BY seq")
        ]

    def _restore(self):
        rows = self._rows()
        if not rows:
            self._record("binding", **self._binding)
            return
        binding = {key: rows[0].get(key) for key in self._binding}
        domain = binding.pop("clock_domain")
        current_domain = self._binding["clock_domain"]
        if (
            rows[0].get("kind") != "binding" or not _opaque(domain)
            or binding != {k: v for k, v in self._binding.items() if k != "clock_domain"}
        ):
            raise EvidenceRejected("the spool has a different owner or clock binding")
        epochs = {domain}
        epoch_changed = False
        recorded_ns = high_water_ns = 0
        for persisted_row in rows:
            row = {"clock_domain": domain, **persisted_row}
            if row["kind"] == "clock_epoch_changed":
                new_domain = row["clock_domain"]
                if (
                    row.get("previous_clock_domain") != domain or not _opaque(new_domain)
                    or new_domain in epochs
                ):
                    raise EvidenceRejected("conflicting clock epoch in witness spool")
                domain = new_domain
                epochs.add(domain)
                epoch_changed = True
                recorded_ns = high_water_ns = 0
            self._validate_coordinates(row, domain, recorded_ns)
            recorded_ns = row.get("recorded_ns", recorded_ns)
            high_water_ns = max(high_water_ns, row["observed_ns"], recorded_ns)
            self._apply(row)
        if current_domain == domain and high_water_ns > self._clock():
            raise EvidenceRejected("the spool clock coordinate is in the future")
        if current_domain != domain:
            if current_domain in epochs:
                raise EvidenceRejected("the spool cannot return to a retired clock epoch")
            self._record("clock_epoch_changed", previous_clock_domain=domain)
            epoch_changed = True
        unsettled = any(not attempt.closed for attempt in self._attempts.values())
        if epoch_changed or (unsettled and self._stop is None):
            self._latch_stop("WITNESS_RECOVERY")
            self._flush_stop()

    @staticmethod
    def _validate_coordinates(row, domain, previous_recorded_ns):
        observed_ns = row["observed_ns"]
        recorded_ns = row.get("recorded_ns")
        if (
            row["clock_domain"] != domain or not _nonnegative_int(observed_ns)
            or recorded_ns is not None and not (
                _nonnegative_int(recorded_ns) and max(previous_recorded_ns, observed_ns) <= recorded_ns
            )
        ):
            raise EvidenceRejected("invalid clock coordinate in witness spool")
        if row["kind"] in _STOP_KINDS and not (
            0 <= row["trigger_ns"] <= observed_ns <= row["admission_closed_ns"]
            and (recorded_ns is None or row["admission_closed_ns"] <= recorded_ns)
        ):
            raise EvidenceRejected("invalid stop ordering in witness spool")

    def _row(self, kind, attempt_id, *, observed_ns=None, **details):
        now = self._clock()
        return {
            "kind": kind, "attempt_id": attempt_id, "clock_domain": self._binding["clock_domain"],
            "recorded_ns": now, "observed_ns": now if observed_ns is None else observed_ns, **details,
        }

    def _record(self, kind, attempt_id=None, *, observed_ns=None, **details):
        self._persist((self._row(kind, attempt_id, observed_ns=observed_ns, **details),))

    @staticmethod
    def _event_key(row):
        kind, attempt_id = row["kind"], row["attempt_id"]
        if kind in {"binding", "stop", "terminal"}:
            return f"{kind}:{attempt_id}"
        if kind == "stop_observed":
            return json.dumps((kind, row["clock_domain"], row["reason"]))
        if kind == "lease_reclaimed":
            return json.dumps((kind, attempt_id, row["lease_id"]))
        return None

    def _persist(self, rows):
        if self._db is None:
            raise PersistenceError("witness spool is closed")
        applied = []
        try:
            with self._db:
                for row in rows:
                    event_key = self._event_key(row)
                    inserted = self._db.execute(
                        "INSERT INTO events (event_key, body) VALUES (?, ?) "
                        "ON CONFLICT(event_key) DO NOTHING",
                        (event_key, json.dumps(row, sort_keys=True)),
                    ).rowcount
                    if not inserted:
                        (body,) = self._db.execute(
                            "SELECT body FROM events WHERE event_key = ?", (event_key,),
                        ).fetchone()
                        durable = json.loads(body)
                        expected = {**row, "recorded_ns": durable["recorded_ns"]}
                        if row["kind"] == "terminal":
                            # A retry acknowledges the original committed terminal.
                            expected.update(
                                observed_ns=durable["observed_ns"],
                                min_available_bytes=durable["min_available_bytes"],
                            )
                        if expected != durable:
                            raise EvidenceRejected("conflicting mandatory event")
                        row = durable
                    applied.append(row)
            for row in applied:
                self._apply(row)
        except BaseException as error:
            self._latch_stop("DATA_LOSS")
            if rows[0]["kind"] not in _STOP_KINDS:
                try:
                    self._flush_stop()
                except PersistenceError:
                    pass
            if isinstance(error, sqlite3.Error):
                raise PersistenceError("mandatory evidence could not be persisted") from None
            raise

    def _apply(self, row):
        kind = row["kind"]
        attempt_id = row["attempt_id"]
        domain = row["clock_domain"]
        if "min_available_bytes" in row or kind in {"reserved", "stop"}:
            with self._gate:
                self._retain_minimum(row.get("min_available_bytes", row.get("available_bytes")))
        if kind in _STOP_KINDS:
            self._apply_stop(row)
        elif kind == "reserved":
            if attempt_id in self._attempts or self._persisted_stops:
                raise EvidenceRejected("conflicting reservation in witness spool")
            self._attempts[attempt_id] = _Attempt(
                row["process_identity"], row["generation"], row["reserved_bytes"],
                row["observed_ns"], domain,
            )
            self._held_bytes += row["reserved_bytes"]
        elif kind == "dispatch_intent":
            attempt = self._attempt(attempt_id)
            if (
                attempt.dispatch_ns is not None or attempt.drain_ns is not None
                or self._persisted_stops or attempt.clock_domain != domain
                or row["observed_ns"] < attempt.reserved_ns
            ):
                raise EvidenceRejected("conflicting dispatch intent in witness spool")
            attempt.dispatch_ns = row["observed_ns"]
        elif kind == "attempt_started":
            attempt = self._attempt(attempt_id)
            if (
                attempt.dispatch_ns is None or attempt.started or attempt.drain_ns is not None
                or self._persisted_stops or attempt.clock_domain != domain
                or row["observed_ns"] < attempt.dispatch_ns
            ):
                raise EvidenceRejected("conflicting start in witness spool")
            attempt.dispatch_ns = row["observed_ns"]
            attempt.started = True
        elif kind == "drained":
            attempt = self._attempt(attempt_id)
            earliest_ns = attempt.reserved_ns if attempt.dispatch_ns is None else attempt.dispatch_ns
            if (
                attempt.drain_ns is not None or row["generation"] != attempt.generation
                or row["process_identity"] != attempt.process_identity
                or row["observer"] != self._binding["observer"]
                or not all(row.get(flag) is True for flag in _SETTLEMENT_FLAGS)
                or domain == attempt.clock_domain and row["observed_ns"] < earliest_ns
            ):
                raise EvidenceRejected("conflicting drain in witness spool")
            attempt.drain_ns = row["observed_ns"]
            attempt.drain_domain = domain
            attempt.drain_metrics = {key: row[key] for key in _DRAIN_METRICS if key in row}
        elif kind == "terminal":
            attempt = self._attempt(attempt_id)
            if (
                attempt.closed or attempt.drain_ns is None or row["drain_ns"] != attempt.drain_ns
                or row.get("drain_clock_domain", domain) != attempt.drain_domain
                or domain == attempt.drain_domain and row["observed_ns"] < attempt.drain_ns
                or row["generation"] != attempt.generation
                or row["released_bytes"] != attempt.reserved_bytes
            ):
                raise EvidenceRejected("conflicting terminal in witness spool")
            attempt.closed = True
            self._held_bytes -= attempt.reserved_bytes
        elif kind not in {"binding", "refused", "evidence_rejected", "clock_epoch_changed", "lease_reclaimed"}:
            raise EvidenceRejected("unknown event in witness spool")

    def _apply_stop(self, row):
        reason = row["reason"]
        key = (row["clock_domain"], reason)
        with self._gate:
            if (
                reason not in _STOP_REASONS | _INTERNAL_STOPS or key in self._persisted_stops
                or (row["kind"] == "stop") == bool(self._persisted_stops)
            ):
                raise EvidenceRejected("conflicting stop in witness spool")
            if key not in self._stops:
                self._stops[key] = {
                    name: value for name, value in row.items()
                    if name not in {"seq", "kind", "attempt_id", "recorded_ns"}
                }
            if row["kind"] == "stop":
                self._stop = self._stops[key]
                self._cleared = False
            self._persisted_stops.add(key)
