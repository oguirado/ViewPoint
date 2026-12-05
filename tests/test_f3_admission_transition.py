"""Offline reference for the F3-1 generation fence and legacy settlement.

Each contender opens its own SQLite connection to the same fixture ledger.
Only legacy fixture requests can reserve bytes. Receipt bindings are synthetic
fixture values; production FC-BOOT binding tuples and dict-typed production
refs are out of scope for this reference ledger.
"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
import json
import math
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest


HELD = "DESK_ADMISSION_HELD"
CAPACITY = "CAPACITY_BELOW_FLOOR"
UNSETTLED = "OUTCOME_UNKNOWN"
TELEMETRY = "TELEMETRY_MISSING_OR_INVALID"
GRANT_SCHEMA = "vp.admission_grant/v1"
RELEASE_SCHEMA = "vp.slot_release_receipt/v1"
RELEASE_PIN = "59f3d9b1bdabd1ef8220a148b40ef8ce8b937038b656ec39e3224d80b5ad48c5"
RESERVATION = 8
FLOOR = 16
AVAILABLE = FLOOR + RESERVATION
MAX_BYTES = 2**63 - 1
MAX_RECEIPT_REF_LEN = 128
MAX_PROOF_LEN = 512


def _is_exact_int(value):
    return type(value) is int


def _valid_telemetry(value):
    return _is_exact_int(value) and 0 <= value <= MAX_BYTES


def _valid_reservation(value):
    return _is_exact_int(value) and 0 < value <= MAX_BYTES


def _valid_receipt_ref(value):
    if type(value) is not str or not 1 <= len(value) <= MAX_RECEIPT_REF_LEN:
        return False
    if value.strip() == "":
        return False
    return not any(ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F for char in value)


def _valid_proof(value):
    if type(value) is not str or not 1 <= len(value) <= MAX_PROOF_LEN:
        return False
    if value.strip() == "":
        return False
    return not any(ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F for char in value)


@dataclass(frozen=True)
class Request:
    receipt_ref: str
    generation: int
    ram_reservation_bytes: int = RESERVATION


class AdmissionLedger:
    def __init__(self, path):
        self.path = path

    def initialize(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript("""
                CREATE TABLE issuer (generation INTEGER, phase TEXT);
                INSERT INTO issuer VALUES (1, 'legacy');
                CREATE TABLE outbox (event TEXT PRIMARY KEY);
                CREATE TABLE grants (receipt_ref TEXT PRIMARY KEY, payload BLOB,
                                     release_pin TEXT, held_bytes INTEGER);
            """)

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def issuer(db):
        return db.execute("SELECT generation, phase FROM issuer").fetchone()

    @staticmethod
    def held_bytes(db):
        return db.execute("SELECT COALESCE(SUM(held_bytes), 0) FROM grants").fetchone()[0]

    def snapshot(self):
        with self.transaction() as db:
            return self.issuer(db), self.held_bytes(db)

    @staticmethod
    def matches_generation(request, generation):
        return _is_exact_int(request.generation) and request.generation == generation

    def issue(self, request, available_bytes):
        with self.transaction() as db:
            generation, phase = self.issuer(db)
            if phase != "legacy" or not self.matches_generation(request, generation):
                return HELD
            if not _valid_receipt_ref(request.receipt_ref):
                return HELD
            if not _valid_reservation(request.ram_reservation_bytes):
                return HELD
            if db.execute("SELECT 1 FROM grants WHERE receipt_ref = ?",
                          (request.receipt_ref,)).fetchone() is not None:
                return HELD
            if not _valid_telemetry(available_bytes):
                return TELEMETRY
            if available_bytes < FLOOR + self.held_bytes(db) + request.ram_reservation_bytes:
                return CAPACITY
            grant = json.dumps({
                "schema": GRANT_SCHEMA,
                "receipt_ref": request.receipt_ref,
                "generation": request.generation,
                "ram_reservation_bytes": request.ram_reservation_bytes,
                "host_id": "fixture-host",
                "boot_id": "fixture-boot",
                "principal_id": "fixture-principal",
                "backend": "qemu",
                "policy": "fixture-legacy",
            }, sort_keys=True).encode("ascii")
            try:
                db.execute("INSERT INTO grants VALUES (?, ?, ?, ?)",
                           (request.receipt_ref, grant, RELEASE_PIN, request.ram_reservation_bytes))
            except sqlite3.IntegrityError:
                return HELD
            return grant

    def stored_grant(self, receipt_ref):
        with self.transaction() as db:
            row = db.execute("SELECT payload FROM grants WHERE receipt_ref = ?",
                             (receipt_ref,)).fetchone()
            return row[0] if row is not None else None

    def settle(self, receipt, *, reader_pin, proven_release_ref):
        if not isinstance(receipt, dict):
            return UNSETTLED
        prior = receipt.get("prior_admission_receipt_ref")
        if not _valid_receipt_ref(prior):
            return UNSETTLED
        with self.transaction() as db:
            row = db.execute("SELECT payload, release_pin, held_bytes FROM grants "
                             "WHERE receipt_ref = ?",
                             (prior,)).fetchone()
            if row is None:
                return UNSETTLED
            payload, original_pin, held = row
            if reader_pin != original_pin or receipt.get("schema") != RELEASE_SCHEMA:
                return UNSETTLED
            try:
                grant = json.loads(payload)
            except (ValueError, TypeError):
                return UNSETTLED
            if not isinstance(grant, dict):
                return UNSETTLED
            binding = ("host_id", "boot_id", "principal_id", "backend", "policy")
            released = receipt.get("ram_released_bytes")
            proof_ref = receipt.get("proof_ref")
            if not _valid_proof(proven_release_ref) or not _valid_proof(proof_ref):
                return UNSETTLED
            try:
                binding_ok = all(receipt.get(field) == grant[field] for field in binding)
            except KeyError:
                return UNSETTLED
            if (not binding_ok or proof_ref != proven_release_ref
                    or receipt.get("disposition") != "released"
                    or not _is_exact_int(released)
                    or released != grant.get("ram_reservation_bytes")):
                return UNSETTLED
            db.execute("UPDATE grants SET held_bytes = 0 WHERE receipt_ref = ?",
                       (prior,))
            return held

    def begin_publication(self):
        with self.transaction() as db:
            db.execute("UPDATE issuer SET generation = generation + 1, phase = 'pending'")

    def publish_hold(self):
        with self.transaction() as db:
            pending = db.execute("UPDATE issuer SET phase = 'held' WHERE phase = 'pending'")
            if pending.rowcount != 1:
                raise ValueError("publication has no pending marker")
            db.execute("INSERT INTO outbox VALUES ('publication')")

    def acknowledge_outbox(self):
        with self.transaction() as db:
            db.execute("DELETE FROM outbox WHERE event = 'publication'")

    def rollback(self, *, ledger_available):
        with self.transaction() as db:
            _, phase = self.issuer(db)
            if (phase != "held" or ledger_available is not True or self.held_bytes(db)
                    or db.execute("SELECT 1 FROM outbox LIMIT 1").fetchone() is not None):
                return HELD
            db.execute("UPDATE issuer SET generation = generation + 1, phase = 'legacy'")
            return None


class AdmissionLedgerWithoutGenerationCheck(AdmissionLedger):
    @staticmethod
    def matches_generation(request, generation):
        return True


class AdmissionTransitionTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.path = Path(directory) / "ledger.sqlite3"
        self.ledger = AdmissionLedger(self.path)
        self.ledger.initialize()

    def test_concurrent_requests_cannot_double_spend(self):
        contenders = (Request("first", 1), Request("second", 1))
        for request in contenders:
            with self.subTest(alone=request.receipt_ref):
                alone = AdmissionLedger(self.path.with_name(request.receipt_ref))
                alone.initialize()
                self.assertIsInstance(alone.issue(request, AVAILABLE), bytes)

        ready = Barrier(len(contenders))

        def issue(request):
            ready.wait(timeout=5)
            try:
                return self.ledger.issue(request, AVAILABLE)
            except sqlite3.OperationalError as error:
                return f"OPERATIONAL:{error}"

        with ThreadPoolExecutor(max_workers=len(contenders)) as pool:
            outcomes = list(pool.map(issue, contenders))

        self.assertEqual(outcomes.count(CAPACITY), 1, outcomes)
        self.assertEqual(sum(isinstance(result, bytes) for result in outcomes), 1, outcomes)
        self.assertFalse(any(isinstance(result, str) and result.startswith("OPERATIONAL")
                             for result in outcomes), outcomes)
        self.assertEqual(self.ledger.snapshot(), ((1, "legacy"), RESERVATION))

    def test_release_uses_original_version_and_settles_once_during_hold(self):
        request = Request("original-grant", 1)
        grant = self.ledger.issue(request, AVAILABLE)
        self.assertIsInstance(grant, bytes)
        self.assertEqual(self.ledger.issue(Request("no-telemetry", 1), None),
                         "TELEMETRY_MISSING_OR_INVALID")
        self.ledger.begin_publication()
        self.ledger.publish_hold()
        self.ledger.acknowledge_outbox()
        self.assertEqual(self.ledger.rollback(ledger_available=True), HELD)
        self.assertEqual(self.ledger.issue(Request("held", 2), None), HELD)

        proof = "independently-proven-release"
        receipt = {
            "schema": RELEASE_SCHEMA,
            "prior_admission_receipt_ref": "original-grant",
            "host_id": "fixture-host",
            "boot_id": "fixture-boot",
            "principal_id": "fixture-principal",
            "backend": "qemu",
            "policy": "fixture-legacy",
            "proof_ref": proof,
            "disposition": "released",
            "ram_released_bytes": RESERVATION,
        }
        for field, invalid in {
            "schema": "unknown-fixture-version",
            "prior_admission_receipt_ref": "unrelated-grant",
            "host_id": "unrelated-host",
            "boot_id": "unrelated-boot",
            "principal_id": "unrelated-principal",
            "backend": "unrelated-backend",
            "policy": "unrelated-policy",
            "proof_ref": "unrelated-proof",
            "disposition": "unknown-disposition",
            "ram_released_bytes": RESERVATION - 1,
        }.items():
            with self.subTest(field=field):
                wrong = {**receipt, field: invalid}
                self.assertEqual(self.ledger.settle(wrong, reader_pin=RELEASE_PIN,
                                                    proven_release_ref=proof), UNSETTLED)
                self.assertEqual(self.ledger.snapshot(), ((2, "held"), RESERVATION))
        wrong_pin = "0" * len(RELEASE_PIN)
        self.assertEqual(self.ledger.settle(receipt, reader_pin=wrong_pin,
                                            proven_release_ref=proof), UNSETTLED)
        self.assertEqual(self.ledger.settle(receipt, reader_pin=RELEASE_PIN,
                                            proven_release_ref=None), UNSETTLED)
        self.assertEqual(self.ledger.snapshot(), ((2, "held"), RESERVATION))

        self.assertEqual(self.ledger.settle(receipt, reader_pin=RELEASE_PIN,
                                            proven_release_ref=proof), RESERVATION)
        self.assertEqual(self.ledger.settle(receipt, reader_pin=RELEASE_PIN,
                                            proven_release_ref=proof), 0)
        self.assertEqual(self.ledger.snapshot(), ((2, "held"), 0))
        self.assertEqual(self.ledger.stored_grant(request.receipt_ref), grant)
        self.assertIsNone(self.ledger.rollback(ledger_available=True))
        self.assertEqual(self.ledger.stored_grant(request.receipt_ref), grant)

    def test_interrupted_publication_and_unproven_drain_hold(self):
        interrupted = subprocess.run([
            sys.executable, "-B", "-c",
            "import os, sys\n"
            "from test_f3_admission_transition import AdmissionLedger\n"
            "AdmissionLedger(sys.argv[1]).begin_publication()\n"
            "os._exit(73)\n",
            str(self.path),
        ], cwd=Path(__file__).resolve().parent, timeout=10, check=False)
        self.assertEqual(interrupted.returncode, 73)
        restarted = AdmissionLedger(self.path)
        request = Request("during-publication", 2)
        self.assertEqual(restarted.snapshot(), ((2, "pending"), 0))
        self.assertEqual(restarted.issue(request, AVAILABLE), HELD)
        self.assertEqual(restarted.rollback(ledger_available=True), HELD)

        restarted.publish_hold()
        self.assertEqual(restarted.snapshot(), ((2, "held"), 0))
        self.assertEqual(restarted.rollback(ledger_available=True), HELD)
        restarted.acknowledge_outbox()
        self.assertEqual(restarted.rollback(ledger_available=False), HELD)
        self.assertEqual(restarted.snapshot(), ((2, "held"), 0))
        self.assertEqual(restarted.issue(request, AVAILABLE), HELD)
        self.assertIsNone(restarted.rollback(ledger_available=True))
        self.assertEqual(restarted.snapshot(), ((3, "legacy"), 0))

    def test_rollback_refuses_delayed_legacy_generation(self):
        delayed = Request("delayed-legacy", 1)
        self.ledger.begin_publication()
        self.ledger.publish_hold()
        self.ledger.acknowledge_outbox()
        self.assertIsNone(self.ledger.rollback(ledger_available=True))
        self.assertEqual(self.ledger.snapshot(), ((3, "legacy"), 0))

        self.assertEqual(self.ledger.issue(delayed, AVAILABLE), HELD)
        self.assertEqual(self.ledger.snapshot(), ((3, "legacy"), 0))
        # Both controls start with the same empty, reopened ledger state.
        mutant = AdmissionLedgerWithoutGenerationCheck(self.path)
        stale_grant = mutant.issue(delayed, AVAILABLE)
        self.assertIsInstance(stale_grant, bytes)
        self.assertEqual(json.loads(stale_grant)["generation"], delayed.generation)
        self.assertEqual(mutant.snapshot(), ((3, "legacy"), RESERVATION))

        control = AdmissionLedger(self.path.with_name("current-generation"))
        control.initialize()
        control.begin_publication()
        control.publish_hold()
        control.acknowledge_outbox()
        self.assertIsNone(control.rollback(ledger_available=True))
        self.assertIsInstance(control.issue(replace(delayed, generation=3), AVAILABLE), bytes)

    def test_non_finite_and_wrong_type_telemetry_never_grants(self):
        cases = [
            ("nan", float("nan")),
            ("inf", math.inf),
            ("neg_inf", -math.inf),
            ("float", 24.5),
            ("str", "24"),
            ("bool", True),
            ("neg", -1),
            ("huge", 10**30),
        ]
        for label, value in cases:
            with self.subTest(case=label):
                ledger = AdmissionLedger(self.path.with_name(f"telemetry-{label}"))
                ledger.initialize()
                self.assertEqual(ledger.issue(Request("probe", 1), value), TELEMETRY)
                self.assertEqual(ledger.snapshot(), ((1, "legacy"), 0))
        # Zero is valid telemetry but fails capacity, pinning `is None` vs falsy.
        ledger = AdmissionLedger(self.path.with_name("telemetry-zero"))
        ledger.initialize()
        self.assertEqual(ledger.issue(Request("probe", 1), 0), CAPACITY)

    def test_invalid_reservation_never_grants_or_credits(self):
        cases = [
            ("neg", -8),
            ("zero", 0),
            ("bool", True),
            ("float", 8.0),
            ("str", "8"),
            ("huge", 2**63),
        ]
        for label, value in cases:
            with self.subTest(case=label):
                ledger = AdmissionLedger(self.path.with_name(f"reservation-{label}"))
                ledger.initialize()
                self.assertEqual(ledger.issue(Request("probe", 1, value), AVAILABLE), HELD)
                self.assertEqual(ledger.snapshot(), ((1, "legacy"), 0))
        ledger = AdmissionLedger(self.path.with_name("reservation-negative-double-spend"))
        ledger.initialize()
        self.assertEqual(ledger.issue(Request("neg-first", 1, -8), AVAILABLE), HELD)
        self.assertIsInstance(ledger.issue(Request("positive-second", 1), AVAILABLE), bytes)

    def test_generation_requires_exact_int(self):
        for label, value in [("float", 1.0), ("bool", True), ("str", "1")]:
            with self.subTest(case=label):
                ledger = AdmissionLedger(self.path.with_name(f"generation-{label}"))
                ledger.initialize()
                self.assertEqual(ledger.issue(Request("probe", value), AVAILABLE), HELD)
                self.assertEqual(ledger.snapshot(), ((1, "legacy"), 0))

    def test_duplicate_receipt_ref_returns_defined_refusal(self):
        self.assertIsInstance(self.ledger.issue(Request("dup", 1), AVAILABLE), bytes)
        self.assertEqual(self.ledger.issue(Request("dup", 1), AVAILABLE), HELD)
        # Duplicate is rejected before capacity, not masked by CAPACITY.
        self.assertEqual(self.ledger.issue(Request("dup", 1), FLOOR + RESERVATION), HELD)
        self.assertEqual(self.ledger.snapshot(), ((1, "legacy"), RESERVATION))

    def test_receipt_ref_requires_bounded_nonempty_identifier(self):
        cases = ["", "   ", "r\x00x", "r\nx", "r" * 129]
        for index, value in enumerate(cases):
            with self.subTest(idx=index):
                ledger = AdmissionLedger(self.path.with_name(f"ref-{index}"))
                ledger.initialize()
                self.assertEqual(ledger.issue(Request(value, 1), AVAILABLE), HELD)
        self.assertEqual(self.ledger.issue(Request("missing-grant", 1), AVAILABLE) is not None,
                         True)

    def test_stored_grant_missing_returns_none(self):
        self.assertIsNone(self.ledger.stored_grant("no-such-grant"))

    def _settled_receipt(self, proof):
        return {
            "schema": RELEASE_SCHEMA,
            "prior_admission_receipt_ref": "settled-grant",
            "host_id": "fixture-host",
            "boot_id": "fixture-boot",
            "principal_id": "fixture-principal",
            "backend": "qemu",
            "policy": "fixture-legacy",
            "proof_ref": proof,
            "disposition": "released",
            "ram_released_bytes": RESERVATION,
        }

    def test_settle_rejects_malformed_receipt_and_payload(self):
        self.assertIsInstance(self.ledger.issue(Request("settled-grant", 1), AVAILABLE), bytes)
        proof = "independently-proven-release"
        for label, value in [("none", None), ("str", "not-a-receipt"), ("list", [])]:
            with self.subTest(case=label):
                self.assertEqual(self.ledger.settle(value, reader_pin=RELEASE_PIN,
                                                    proven_release_ref=proof), UNSETTLED)
        # Corrupt the stored payload to pin the JSON decode guard.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE grants SET payload = ? WHERE receipt_ref = ?",
                       (b"not-json", "settled-grant"))
        self.assertEqual(self.ledger.settle(self._settled_receipt(proof),
                                            reader_pin=RELEASE_PIN,
                                            proven_release_ref=proof), UNSETTLED)
        self.assertEqual(self.ledger.snapshot(), ((1, "legacy"), RESERVATION))

    def test_settle_rejects_empty_proof(self):
        self.assertIsInstance(self.ledger.issue(Request("settled-grant", 1), AVAILABLE), bytes)
        for label, proven, proof_ref in [("empty-both", "", ""), ("blank", "  ", "  ")]:
            with self.subTest(case=label):
                self.assertEqual(self.ledger.settle(self._settled_receipt(proof_ref),
                                                    reader_pin=RELEASE_PIN,
                                                    proven_release_ref=proven), UNSETTLED)
                self.assertEqual(self.ledger.snapshot(), ((1, "legacy"), RESERVATION))

    def test_settle_rejects_non_int_equal_released_bytes(self):
        self.assertIsInstance(self.ledger.issue(Request("settled-grant", 1), AVAILABLE), bytes)
        proof = "independently-proven-release"
        for label, value in [("float", float(RESERVATION)), ("str", str(RESERVATION)),
                             ("bool", True)]:
            with self.subTest(case=label):
                receipt = {**self._settled_receipt(proof), "ram_released_bytes": value}
                self.assertEqual(self.ledger.settle(receipt, reader_pin=RELEASE_PIN,
                                                    proven_release_ref=proof), UNSETTLED)
                self.assertEqual(self.ledger.snapshot(), ((1, "legacy"), RESERVATION))

    def test_publish_hold_requires_pending_and_leaves_state_unchanged(self):
        before = self.ledger.snapshot()
        with self.assertRaises(ValueError):
            self.ledger.publish_hold()
        self.assertEqual(self.ledger.snapshot(), before)
        self.ledger.begin_publication()
        self.ledger.publish_hold()
        held = self.ledger.snapshot()
        self.assertEqual(held, ((2, "held"), 0))
        with self.assertRaises(ValueError):
            self.ledger.publish_hold()
        self.assertEqual(self.ledger.snapshot(), held)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0], 1)

    def test_rollback_requires_exact_true_sentinel(self):
        self.ledger.begin_publication()
        self.ledger.publish_hold()
        self.ledger.acknowledge_outbox()
        for label, value in [("one", 1), ("zero", 0), ("none", None), ("empty", "")]:
            with self.subTest(case=label):
                ledger = AdmissionLedger(self.path.with_name(f"rollback-{label}"))
                ledger.initialize()
                ledger.begin_publication()
                ledger.publish_hold()
                ledger.acknowledge_outbox()
                self.assertEqual(ledger.rollback(ledger_available=value), HELD)
        self.assertEqual(self.ledger.rollback(ledger_available=1), HELD)
        self.assertIsNone(self.ledger.rollback(ledger_available=True))
